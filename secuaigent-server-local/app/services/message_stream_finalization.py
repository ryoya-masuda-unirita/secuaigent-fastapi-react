"""メッセージストリーミングの処理。"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.waha_client import (
    SLOT_OUTPUT,
    ResultStatus,
)
from app.core.errors import EntityNotFoundError
from app.models import MessageContent, MessageContentStatus
from app.repositories import message_content_repository
from app.schemas.message import (
    RetrievalAnswer,
    create_message_content_response,
)
from app.schemas.sse import (
    error_event,
    message_content_event,
    message_stop_event,
    text_delta_event,
)
from app.services import library_content_service
from app.services.message_stream_state import StreamMode, StreamRuntime

if TYPE_CHECKING:
    from app.services.message_content_stream_service import MessageContentStreamService

logger = logging.getLogger(__name__)


LIBRARY_TITLE_MAX_LENGTH = 255


def _truncate_library_title(title: str) -> str:
    """生成したタイトルを、ローカルの ``library_contents.title`` の長さに切り詰める。

    タイトルと本文を同じ行に保存するため、長すぎるタイトルで本文まで保存できなく
    ならないよう、NAW の生成処理と同じく切り詰める。

    Parameters
    ----------
    title : str
        生成したタイトル。

    Returns
    -------
    str
        255 文字以内のタイトル。
    """
    return title[:LIBRARY_TITLE_MAX_LENGTH]


async def _try_finalize(
    self: MessageContentStreamService, runtime: StreamRuntime
) -> None:
    """Waha! の結果が SUCCESS なら、ストリームの終端を待たずに確定する。

    ストリームファイルは途中経過の中継用で、完了の必須条件ではない。確定前に
    ストリームファイルの読み残しを送り、Waha! の出力ファイルから回答を保存して
    クライアントへ回答・完了のイベントを送る。確定処理に失敗したらメッセージ
    内容をエラーにする。ストリームの監視と結果のポーリングの両方から呼ばれる
    ため、最初に入った方だけが確定させる。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    """
    if runtime.finalized or runtime.result_status != ResultStatus.SUCCESS:
        return
    if runtime.finalize_started:
        # tail の読み取り（スレッド）を待つ間に、もう一方のタスクも確定処理に
        # 入ってくることがあるため、最初に入った方だけが確定させる
        return
    runtime.finalize_started = True
    if not runtime.file_terminal_reached:
        logger.warning(
            "Finalizing without stream terminal event; using Waha outputfile. "
            "messageContentId=%s, path=%s",
            runtime.session.message_content_id,
            runtime.session.stream_file_path,
        )
    await self._drain_pending_stream_events(runtime)
    if runtime.finalized:
        return
    runtime.finalized = True
    self._cancel_other_poll_tasks(runtime)

    logger.info(
        "Finalizing stream: messageContentId=%s, wahaSessionId=%s",
        runtime.session.message_content_id,
        runtime.waha_session_id,
    )
    try:
        response = await self._waha.download_file(
            runtime.waha_session_id or "", SLOT_OUTPUT
        )
        # 出力ファイルは回答の本文なので、中身は出さず、長さだけを出す
        logger.info(
            "Waha outputfile downloaded: messageContentId=%s, length=%s",
            runtime.session.message_content_id,
            None if response is None else len(response),
        )
        answer = RetrievalAnswer.from_output_file(response)
        response_dto = await self._update_message_content_success(
            runtime.session.message_content_id, answer
        )
        await self._persist_generated_library(runtime)
        if runtime.mode == StreamMode.NAW_COMPATIBLE:
            self._send_event(runtime, text_delta_event(answer.answer or ""))
            self._send_event(runtime, message_stop_event(0, 0))
            self._send_event(runtime, message_content_event(response_dto))
        logger.info(
            "Stream completed successfully: messageContentId=%s",
            runtime.session.message_content_id,
        )
    except Exception as e:
        logger.exception("Failed to finalize streaming message content")
        await self._mark_message_content_error(
            runtime.session.message_content_id, str(e)
        )
        self._send_event(runtime, error_event(str(e)))
    finally:
        self._close(runtime)
        await self._cleanup(runtime)


async def _drain_pending_stream_events(
    self: MessageContentStreamService, runtime: StreamRuntime
) -> None:
    """確定の直前に、ストリームファイルの読み残しを読んでクライアントへ送る。

    読み残しの失敗で回答の確定まで失敗にしないよう、例外は警告ログに出して
    握りつぶす。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    """
    try:
        total = await self._process_stream_file_read(runtime, attempt_finalize=False)
        if total > 0:
            logger.info(
                "Stream file drained before finalize: messageContentId=%s, "
                "totalChunks=%d",
                runtime.session.message_content_id,
                total,
            )
    except Exception:
        logger.warning(
            "Failed to drain stream file before finalize: messageContentId=%s",
            runtime.session.message_content_id,
            exc_info=True,
        )


async def _finalize_with_error(
    self: MessageContentStreamService, runtime: StreamRuntime, message: str
) -> None:
    """メッセージ内容をエラーで確定させ、クライアントへエラーを送って閉じる。

    既に確定していれば何もしない。`NAW_COMPATIBLE` ではエラー後のメッセージ
    内容も送る。DB の更新に失敗してもレスポンスを閉じて Waha! のセッションを
    終える。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    message : str
        回答として保存し、クライアントへ送るエラーメッセージ。
    """
    if runtime.finalized:
        return
    runtime.finalized = True
    self._cancel_other_poll_tasks(runtime)
    logger.warning(
        "Finalizing stream with error: messageContentId=%s, wahaSessionId=%s, "
        "reason=%s, fileTerminal=%s, wahaStatus=%s",
        runtime.session.message_content_id,
        runtime.waha_session_id,
        message,
        runtime.file_terminal_reached,
        runtime.result_status,
    )
    try:
        response_dto = await self._mark_message_content_error(
            runtime.session.message_content_id, message
        )
        self._send_event(runtime, error_event(message))
        if runtime.mode == StreamMode.NAW_COMPATIBLE and response_dto is not None:
            self._send_event(runtime, message_content_event(response_dto))
    finally:
        self._close(runtime)
        await self._cleanup(runtime)


def _cancel_other_poll_tasks(
    self: MessageContentStreamService, runtime: StreamRuntime
) -> None:
    """確定後に不要になったポーリングのタスクを止める。

    自分自身を取り消すと以降の await で中断されて確定処理が終わらないため、
    呼び出し元のタスク以外だけを止める。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    """
    # 自分自身をキャンセルすると以降の await で中断されるため、他のタスクのみ止める
    current = asyncio.current_task()
    for task in runtime.poll_tasks:
        if task is not current:
            task.cancel()


async def _cleanup(self: MessageContentStreamService, runtime: StreamRuntime) -> None:
    """Waha! のセッションを終える。

    ストリームファイルは調査用に残す（移植元どおり。定期削除で掃除する）。
    セッションの終了に失敗しても確定済みの結果には影響しないため、警告ログに
    出して続ける。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    """
    # ストリームファイルは調査用に残す（移植元どおり。定期削除で掃除する）
    if runtime.waha_session_id is None:
        return
    try:
        await self._waha.end_session(runtime.waha_session_id)
    except Exception:
        logger.warning(
            "Failed to end Waha session %s", runtime.waha_session_id, exc_info=True
        )


async def _update_message_content_success(
    self: MessageContentStreamService, message_content_id: str, answer: RetrievalAnswer
) -> dict[str, Any]:
    """Waha! の回答でメッセージ内容を更新し、成功として保存する。

    参照元がなければ文脈と参照元ファイルパスを空にする。バックグラウンドで
    動くため、リクエストとは別のセッションで更新する。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    message_content_id : str
        メッセージ内容 ID。
    answer : RetrievalAnswer
        Waha! の出力ファイルから読んだ回答。

    Returns
    -------
    dict[str, Any]
        更新後のメッセージ内容のレスポンス（添付ファイルを含む）。

    Raises
    ------
    EntityNotFoundError
        メッセージ内容が見つからない場合（生成中に削除された場合など）。
    """
    async with self._session_factory() as session:
        content = await message_content_repository.find_by_id(
            session, message_content_id
        )
        if content is None:
            raise EntityNotFoundError("対象データが見つかりません")
        content.status = MessageContentStatus.OK.value
        content.answer = answer.answer or ""
        if answer.references:
            content.context = answer.context_text()
            content.set_reference_file_paths(answer.filepaths)
        else:
            content.context = None
            content.set_reference_file_paths([])
        content.touch()
        await session.commit()
        return await self._to_response(session, content)


async def _mark_message_content_error(
    self: MessageContentStreamService, message_content_id: str, message: str
) -> dict[str, Any] | None:
    """メッセージ内容をエラー状態にし、エラーメッセージを回答として保存する。

    DB の更新に失敗しても、クライアントへのエラー通知と後始末を続けるため、
    例外はログに出して握りつぶす。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    message_content_id : str
        メッセージ内容 ID。
    message : str
        回答として保存するエラーメッセージ。

    Returns
    -------
    dict[str, Any] | None
        更新後のメッセージ内容のレスポンス。レコードがない・更新に失敗した
        場合は None。
    """
    try:
        async with self._session_factory() as session:
            content = await message_content_repository.find_by_id(
                session, message_content_id
            )
            if content is None:
                return None
            content.status = MessageContentStatus.ERROR.value
            content.answer = message
            content.touch()
            await session.commit()
            return await self._to_response(session, content)
    except Exception:
        # DB 更新に失敗してもクライアントへのエラー通知と後始末は行う
        logger.exception(
            "Failed to mark message content as error: messageContentId=%s",
            message_content_id,
        )
        return None


async def _to_response(
    session: AsyncSession, content: MessageContent
) -> dict[str, Any]:
    """メッセージ内容を添付ファイル付きのレスポンス形式に変換する。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    session : AsyncSession
        添付ファイルの取得に使う DB セッション。
    content : MessageContent
        変換するメッセージ内容。

    Returns
    -------
    dict[str, Any]
        メッセージ内容のレスポンス。
    """
    files = await message_content_repository.find_files_by_content_ids(
        session, [content.id]
    )
    return create_message_content_response(content, files[content.id])


async def _persist_generated_library(
    self: MessageContentStreamService, runtime: StreamRuntime
) -> None:
    """ストリームで受け取ったライブラリのタイトルと本文をローカルに保存する。

    タイトルは NAW に送らず、NAW にはタイトルがローカルにあることを示す目印だけを
    送る（NAW-1471）。ライブラリを作っていなければ何もしない。タイトルが空なら
    NAW には何も伝えず、NAW の一覧に出さない（タイトルが null のライブラリは
    「生成中・失敗」の扱い）。ライブラリの保存失敗で回答全体を失敗にはしない
    （移植元どおり）ため、例外はログに出して握りつぶす。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    """
    if not runtime.library_id or not runtime.library_id.strip():
        return
    try:
        title = _truncate_library_title("".join(runtime.library_title).strip())
        async with self._session_factory() as session:
            await library_content_service.save_generated_library(
                session,
                runtime.library_id,
                title or None,
                "".join(runtime.library_content),
            )
        if title:
            await self._naw.mark_library_title_stored_locally(
                runtime.library_id,
                runtime.command.access_token,
                runtime.command.tenant_id,
            )
    except Exception:
        # ライブラリの保存失敗で回答全体を失敗にはしない（移植元どおり）
        logger.exception(
            "Failed to persist generated library: messageContentId=%s, libraryId=%s",
            runtime.session.message_content_id,
            runtime.library_id,
        )
