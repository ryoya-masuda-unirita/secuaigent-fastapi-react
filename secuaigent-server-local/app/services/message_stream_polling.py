"""メッセージストリーミングの処理。"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING

from app.clients.waha_client import (
    ResultStatus,
)
from app.core.config import MS_PER_SECOND
from app.services.message_stream_state import StreamMode, StreamRuntime
from app.services.stream.tail_reader import (
    TerminalType,
    extract_data_payload,
)

if TYPE_CHECKING:
    from app.services.message_content_stream_service import MessageContentStreamService

logger = logging.getLogger(__name__)

FORWARD_EVENT_TYPES = frozenset(
    {"reasoning_delta", "library_title_delta", "library_content_delta"}
)

IGNORED_EVENT_TYPES = frozenset(
    {"text_delta", "message_stop", "message_content", "completed", "error"}
)

STREAM_ERROR_TERMINAL_MESSAGE = "ストリームが error イベントで終了しました。"

JOB_FAILURE_MESSAGE = "ジョブの実行に失敗しました。"


def _start_polling(self: MessageContentStreamService, runtime: StreamRuntime) -> None:
    """ストリームファイルの追従と Waha! の結果のポーリングを始める。

    二重に起動しないよう、既に始めていれば何もしない。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    """
    if runtime.poll_tasks:
        return
    runtime.poll_tasks = [
        self._spawn(self._tail_loop(runtime)),
        self._spawn(self._result_loop(runtime)),
    ]


async def _tail_loop(self: MessageContentStreamService, runtime: StreamRuntime) -> None:
    """確定するまで、一定間隔でストリームファイルを読み進める。

    読み取りに失敗したら、メッセージ内容をエラーで確定させて終わる。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    """
    interval = self._settings.stream_tail_poll_interval_ms / MS_PER_SECOND
    while not runtime.finalized:
        try:
            await self._process_stream_file_read(runtime, attempt_finalize=True)
        except Exception as e:
            logger.exception(
                "Failed to poll stream file: messageContentId=%s, path=%s",
                runtime.session.message_content_id,
                runtime.session.stream_file_path,
            )
            runtime.result_status = ResultStatus.FAILURE
            await self._finalize_with_error(runtime, str(e))
            return
        await asyncio.sleep(interval)


async def _result_loop(
    self: MessageContentStreamService, runtime: StreamRuntime
) -> None:
    """確定するまで、一定間隔で Waha! のジョブの状態を問い合わせる。

    ジョブ起動直後の未確定な応答を FAILURE と誤判定しないよう、初回も間隔を
    空けてから問い合わせる。SUCCESS なら確定処理へ進み、FAILURE や問い合わせの
    失敗ならエラーで確定させる。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    """
    # ジョブ起動直後の未確定応答を FAILURE と誤判定しないよう、初回も間隔を空ける
    interval = self._settings.stream_result_poll_interval_ms / MS_PER_SECOND
    while True:
        await asyncio.sleep(interval)
        if runtime.finalized or runtime.waha_session_id is None:
            return
        try:
            status = await self._waha.poll_result_once(runtime.waha_session_id)
        except Exception as e:
            logger.exception(
                "Failed to poll Waha result: messageContentId=%s",
                runtime.session.message_content_id,
            )
            runtime.result_status = ResultStatus.FAILURE
            await self._finalize_with_error(runtime, str(e))
            return
        if status != runtime.result_status:
            logger.info(
                "Waha result status changed: messageContentId=%s, %s -> %s, "
                "fileTerminal=%s",
                runtime.session.message_content_id,
                runtime.result_status,
                status,
                runtime.file_terminal_reached,
            )
        runtime.result_status = status
        if status == ResultStatus.FAILURE:
            await self._finalize_with_error(runtime, JOB_FAILURE_MESSAGE)
            return
        if status == ResultStatus.SUCCESS:
            await self._try_finalize(runtime)
            return


async def _process_stream_file_read(
    self: MessageContentStreamService, runtime: StreamRuntime, *, attempt_finalize: bool
) -> int:
    """ストリームファイルの追記分を読み、イベントをクライアントへ中継する。

    ファイルの読み取りでイベントループを止めないようスレッドで読み、読み取り
    位置が競合しないようロックで 1 つずつにする。error の終端イベントを読んだら
    エラーで確定させる。Waha! が SUCCESS なのにファイルが空のままなら、
    調査用に 1 回だけ警告ログを出す。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    attempt_finalize : bool
        読み終えた後に確定処理を試みるか。確定処理の中から読み残しを読む
        ときは False にする。

    Returns
    -------
    int
        今回読み取ったイベントの数。
    """
    path = runtime.session.stream_file_path
    if (
        runtime.result_status == ResultStatus.SUCCESS
        and not runtime.file_terminal_reached
        and not runtime.empty_stream_file_logged
        and (not path.exists() or path.stat().st_size == 0)
    ):
        logger.warning(
            "Waha SUCCESS but stream file is still empty: messageContentId=%s, path=%s",
            runtime.session.message_content_id,
            path,
        )
        runtime.empty_stream_file_logged = True

    # ファイルの読み取りでイベントループを止めないよう、スレッドで読む
    async with runtime.tail_read_lock:
        result = await asyncio.to_thread(runtime.tail_reader.read_new, path)
    for chunk in result.chunks:
        self._handle_stream_chunk(runtime, chunk)
    if result.terminal_reached:
        runtime.file_terminal_reached = True
        logger.info(
            "Stream file terminal reached: messageContentId=%s, terminalType=%s",
            runtime.session.message_content_id,
            result.terminal_type,
        )
        if result.terminal_type == TerminalType.ERROR:
            runtime.result_status = ResultStatus.FAILURE
            await self._finalize_with_error(runtime, STREAM_ERROR_TERMINAL_MESSAGE)
            return len(result.chunks)
    if attempt_finalize:
        await self._try_finalize(runtime)
    return len(result.chunks)


def _handle_stream_chunk(
    self: MessageContentStreamService, runtime: StreamRuntime, event_block: str
) -> None:
    """ストリームファイルの 1 イベントを、送信形式に合わせてクライアントへ中継する。

    `LEGACY_PASSTHROUGH` なら `data:` をそのまま送る。`NAW_COMPATIBLE` なら
    推論・ライブラリの途中経過だけを送り、回答・完了のイベントは Waha! の
    出力ファイルで確定するため無視する。ライブラリのタイトル・本文の断片は
    確定時に保存するため貯めておく。

    Parameters
    ----------
    self : MessageContentStreamService
        ストリーム処理を管理するサービス。
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    event_block : str
        1 イベント分のテキスト。

    Raises
    ------
    json.JSONDecodeError
        `NAW_COMPATIBLE` で `data:` が JSON でない場合（呼び出し元でエラーとして
        確定させる）。
    """
    payload = extract_data_payload(event_block)
    if payload is None:
        return
    if runtime.mode == StreamMode.LEGACY_PASSTHROUGH:
        self._send_raw(runtime, payload)
        return
    if not payload:
        # 移植元（Jackson の readTree）は空の data を MissingNode として読み、
        # type が空になるため転送も終端判定もせずに無視する
        return

    node = json.loads(payload)
    event_type = node.get("type") if isinstance(node, dict) else None
    if event_type in IGNORED_EVENT_TYPES:
        logger.debug(
            "Ignoring stream event (completion comes from outputfile): "
            "messageContentId=%s, type=%s",
            runtime.session.message_content_id,
            event_type,
        )
        return
    if event_type in FORWARD_EVENT_TYPES:
        self._send_raw(runtime, payload)
        text = node.get("text")
        text = text if isinstance(text, str) else ""
        if event_type == "library_title_delta":
            runtime.library_title.append(text)
        elif event_type == "library_content_delta":
            runtime.library_content.append(text)
