"""メッセージストリーミングの処理。"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.waha_client import (
    SLOT_TEXTDATA,
    ResultStatus,
)
from app.core.errors import EntityNotFoundError
from app.core.ids import create_unique_id
from app.core.jsonutil import to_compact_json
from app.models import MessageContent, MessageContentStatus
from app.repositories import message_content_repository
from app.schemas.message import (
    CreateMessageContentCommand,
)
from app.schemas.sse import (
    library_id_event,
)
from app.services.message_content_service import (
    add_new_message_content,
    ensure_message_id_available,
    save_attachment_files,
    validate_target,
)
from app.services.message_stream_state import StreamRuntime, StreamSession
from app.services.waha_inputs import upload_question_history_and_attachment

if TYPE_CHECKING:
    from app.services.message_content_stream_service import MessageContentStreamService

logger = logging.getLogger(__name__)

TEXT_DATA_FILENAME = "textData.json"

STREAM_FILE_SUFFIX = ".txt"


async def prepare_stream(
    self: MessageContentStreamService,
    session: AsyncSession,
    command: CreateMessageContentCommand,
) -> StreamSession:
    """生成結果を保存するメッセージ内容のレコードとストリームファイルを準備する。

    メッセージ内容 ID の指定があれば既存のレコードの回答を空に戻し（回答の
    再生成）、なければ新しく登録して添付ファイルも保存する。リクエスト処理中に
    同期的に行い、エラーは HTTP エラーとして返す。ストリームファイルの作成に
    失敗したときに仮のレコードが残らないよう（message_id は一意のため、残ると
    同じ messageId で再試行できない）、ファイルを作ってからコミットする。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    session : AsyncSession
        リクエストの DB セッション。
    command : CreateMessageContentCommand
        メッセージ内容の生成要求。

    Returns
    -------
    StreamSession
        準備したメッセージ内容 ID とストリームファイルのパス。

    Raises
    ------
    BadRequestError
        生成の対象が指定されていない場合。
    EntityNotFoundError
        指定したメッセージ内容 ID のレコードがない場合。
    ResponseStatusError
        新しい質問のメッセージ ID が登録済みの場合（409）。
    """
    validate_target(command)
    message_id = command.message_id
    if command.message_content_id is not None:
        content = await message_content_repository.find_by_id(
            session, command.message_content_id
        )
        if content is None:
            raise EntityNotFoundError("対象データが見つかりません")
        message_id = content.message_id
        content.answer = ""
        content.context = None
        content.set_reference_file_paths([])
        content.status = MessageContentStatus.OK.value
        content.touch()
    else:
        await ensure_message_id_available(session, message_id or "")
        content_id = await create_unique_id(
            lambda c: message_content_repository.exists_by_id(session, c)
        )
        content = MessageContent(
            id=content_id,
            message_id=message_id or "",
            status=MessageContentStatus.OK.value,
            question=command.user_input or "",
            answer="",
        )
        await add_new_message_content(session, content)
        await save_attachment_files(session, content.id, command.attachment_files)
    # ストリームファイルの作成に失敗したら仮レコードも残さないよう、コミット前に作る
    # （message_id は一意のため、残ると同じ messageId で再試行できなくなる）
    stream_file_path = self._prepare_stream_file(content.id)
    await session.commit()

    logger.info(
        "Stream session prepared: messageContentId=%s, messageId=%s, streamfilepath=%s",
        content.id,
        message_id,
        self._waha_path(stream_file_path),
    )
    return StreamSession(
        message_content_id=content.id,
        message_id=message_id or "",
        stream_file_path=stream_file_path,
    )


def _prepare_stream_file(
    self: MessageContentStreamService, message_content_id: str
) -> Path:
    """Waha! が途中経過を書き込む空のストリームファイルを作る。

    同じメッセージ内容 ID で再生成するときに前回の内容を読まないよう、
    既存のファイルは消してから作り直す。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    message_content_id : str
        メッセージ内容 ID（ファイル名に使う）。

    Returns
    -------
    Path
        作成したストリームファイルの絶対パス。
    """
    output_dir = Path(self._settings.stream_output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    stream_file = output_dir / f"{message_content_id}{STREAM_FILE_SUFFIX}"
    stream_file.unlink(missing_ok=True)
    stream_file.touch()
    return stream_file


def _waha_path(self: MessageContentStreamService, stream_file: Path) -> str:
    """Waha! から見たストリームファイルのパス。

    Waha! が別のコンテナ・ホストで動く場合、共有ディレクトリのマウント先が
    異なるため、設定があればディレクトリ部分を置き換える。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    stream_file : Path
        このサーバーから見たストリームファイルのパス。

    Returns
    -------
    str
        Waha! に渡すパス。設定がなければ元のパスのまま。
    """
    waha_dir = self._settings.stream_waha_output_dir
    if not waha_dir:
        return str(stream_file)
    return f"{waha_dir.rstrip('/')}/{stream_file.name}"


async def _start_waha_job(
    self: MessageContentStreamService, runtime: StreamRuntime
) -> None:
    """Waha! のジョブを起動し、終わるまで待つ。

    ライブラリを作る場合は先に NAW にライブラリを作って ID をクライアントへ送る。
    入力ファイルをアップロードしたらポーリングを始めてからジョブを実行する
    （実行 API はジョブが終わるまで戻らないため）。途中で失敗したら、例外を
    外に出さずにメッセージ内容をエラーで確定させる。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    """
    stream_file_path = self._waha_path(runtime.session.stream_file_path)
    try:
        logger.info(
            "Starting Waha job: messageContentId=%s, assistantId=%s, streamfilepath=%s",
            runtime.session.message_content_id,
            runtime.command.assistant_id,
            stream_file_path,
        )
        if runtime.command.create_library:
            runtime.library_id = await self._naw.create_library_stub(
                runtime.command.message_id,
                runtime.command.access_token,
                runtime.command.tenant_id,
            )
            logger.info(
                "Created NAW library stub: messageContentId=%s, libraryId=%s",
                runtime.session.message_content_id,
                runtime.library_id,
            )
            self._send_event(runtime, library_id_event(runtime.library_id))

        runtime.waha_session_id = await self._waha.start_session()
        await self._upload_inputs(runtime, stream_file_path)
        self._start_polling(runtime)
        await self._waha.execute_with_stream_file(
            runtime.waha_session_id,
            runtime.command.assistant_id or "",
            stream_file_path,
        )
        logger.info(
            "Waha execute finished: messageContentId=%s, wahaSessionId=%s",
            runtime.session.message_content_id,
            runtime.waha_session_id,
        )
    except Exception as e:
        logger.exception(
            "Failed to start Waha streaming job: messageContentId=%s, wahaSessionId=%s",
            runtime.session.message_content_id,
            runtime.waha_session_id,
        )
        runtime.result_status = ResultStatus.FAILURE
        await self._finalize_with_error(runtime, str(e))


async def _upload_inputs(
    self: MessageContentStreamService, runtime: StreamRuntime, stream_file_path: str
) -> None:
    """Waha! のセッションに、生成に使う入力ファイルをアップロードする。

    ストリームファイルのパスなどを入れた textData.json と、質問・会話履歴・
    添付ファイルを送る。ログには、これらの本文・アクセストークンの値を出さない
    （件数・ID・ツール名・トークンの有無だけを出す）。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    stream_file_path : str
        Waha! から見たストリームファイルのパス。

    Raises
    ------
    RuntimeError
        Waha! のセッションを開始していない場合。
    """
    if runtime.waha_session_id is None:
        raise RuntimeError("Waha session is not started")
    text_data = self._build_text_data(runtime, stream_file_path)
    # 本文・アクセストークンの値は出さない（ログを見られる人に漏れるため。DEBUG でも同じ）。
    # ストリームファイルのパス・ツール名・メッセージ ID・トークンの有無だけを出す
    logger.info(
        "Preparing textData.json: messageContentId=%s, wahaSessionId=%s, "
        "streamfilepath=%s, createLibrary=%s, tools=%s, messageId=%s, "
        "hasAccessToken=%s",
        runtime.session.message_content_id,
        runtime.waha_session_id,
        stream_file_path,
        runtime.command.create_library,
        [t.name for t in runtime.command.tools],
        runtime.session.message_id,
        bool(runtime.command.access_token),
    )
    await self._waha.upload_file(
        filename=TEXT_DATA_FILENAME,
        content=to_compact_json(text_data).encode("utf-8"),
        slot=SLOT_TEXTDATA,
        session_id=runtime.waha_session_id,
    )
    await upload_question_history_and_attachment(
        self._waha, runtime.command, runtime.waha_session_id
    )


def _build_text_data(runtime: StreamRuntime, stream_file_path: str) -> dict[str, Any]:
    """移植元 WahaTextDataDTO（@JsonInclude(NON_NULL)、空の tools は省略）。

    Waha! に渡す textData.json の内容を作る。値がない項目は移植元と同じく
    キーごと省く。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    stream_file_path : str
        Waha! から見たストリームファイルのパス。

    Returns
    -------
    dict[str, Any]
        textData.json の内容。
    """
    text_data: dict[str, Any] = {
        "streamfilepath": stream_file_path,
        "createLibrary": runtime.command.create_library,
    }
    if runtime.command.tools:
        text_data["tools"] = [{"name": t.name} for t in runtime.command.tools]
    if runtime.command.access_token is not None:
        text_data["accessToken"] = runtime.command.access_token
    if runtime.session.message_id:
        text_data["messageId"] = runtime.session.message_id
    return text_data
