"""移植元 MessageContentStreamService（SSE でのメッセージ生成）の移植。

移植元はスレッドプール + ScheduledExecutorService で
「Waha! ジョブ起動」「ストリームファイルの追従読み取り」「Waha! 結果ポーリング」を
並行させていた。ここでは同じ 3 つを asyncio のタスクで並行させ、クライアントへは
キュー経由で SSE を送る。クライアントが切断しても処理は最後まで続け、DB に結果を残す。
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clients.naw_api_client import NawApiClient
from app.clients.waha_client import (
    WahaClient,
)
from app.core.config import MS_PER_SECOND, Settings
from app.schemas.message import (
    CreateMessageContentCommand,
)
from app.services import (
    message_stream_events,
    message_stream_finalization,
    message_stream_polling,
    message_stream_preparation,
    message_stream_state,
)

logger = logging.getLogger(__name__)

TEXT_DATA_FILENAME = "textData.json"
STREAM_FILE_SUFFIX = ".txt"
# ローカルの library_contents.title の長さ（NAW の libraries.title と同じ）
LIBRARY_TITLE_MAX_LENGTH = message_stream_finalization.LIBRARY_TITLE_MAX_LENGTH

# NAW 互換モードでクライアントへ中継するストリームファイルのイベント
FORWARD_EVENT_TYPES = frozenset(
    {"reasoning_delta", "library_title_delta", "library_content_delta"}
)
# 完了・回答は Waha! の outputfile から確定するため、ストリーム側のものは無視する
IGNORED_EVENT_TYPES = frozenset(
    {"text_delta", "message_stop", "message_content", "completed", "error"}
)
STREAM_ERROR_TERMINAL_MESSAGE = "ストリームが error イベントで終了しました。"
JOB_FAILURE_MESSAGE = "ジョブの実行に失敗しました。"


StreamMode = message_stream_state.StreamMode


StreamSession = message_stream_state.StreamSession


_truncate_library_title = message_stream_finalization._truncate_library_title


StreamRuntime = message_stream_state.StreamRuntime


class MessageContentStreamService:
    """SSE でメッセージ内容を生成するサービス（移植元 MessageContentStreamService）。

    リクエスト処理中にメッセージ内容のレコードとストリームファイルを準備し、
    Waha! ジョブの起動・ストリームファイルの追従・結果のポーリングを asyncio の
    バックグラウンドタスクで並行させる。クライアントが切断しても処理は最後まで
    続け、結果を DB に残す。
    """

    def __init__(
        self,
        *,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        waha: WahaClient,
        naw: NawApiClient,
    ) -> None:
        """依存するクライアントと設定を受け取ってサービスを作る。

        Parameters
        ----------
        settings : Settings
            アプリの設定（ストリームファイルの出力先・ポーリング間隔など）。
        session_factory : async_sessionmaker[AsyncSession]
            バックグラウンドで DB を更新するときに使うセッションの生成元。
            リクエストのセッションはレスポンス後に閉じられるため、別に作る。
        waha : WahaClient
            Waha! の API クライアント。
        naw : NawApiClient
            ライブラリの作成・タイトル更新に使う NAW API のクライアント。
        """
        self._settings = settings
        self._session_factory = session_factory
        self._waha = waha
        self._naw = naw
        # バックグラウンドタスクは参照を持たないと GC で消えるため保持する
        self._tasks: set[asyncio.Task[None]] = set()

    # ------------------------------------------------------------------
    # 準備（リクエスト処理中に同期的に行い、エラーは HTTP エラーで返す）
    # ------------------------------------------------------------------
    prepare_stream = message_stream_preparation.prepare_stream

    _prepare_stream_file = message_stream_preparation._prepare_stream_file

    _waha_path = message_stream_preparation._waha_path

    # ------------------------------------------------------------------
    # ストリーミング開始
    # ------------------------------------------------------------------
    def start_streaming(
        self,
        command: CreateMessageContentCommand,
        session: StreamSession,
        mode: StreamMode,
    ) -> StreamRuntime:
        """実行状態を作り、Waha! ジョブの起動をバックグラウンドで始める。

        レスポンスを待たせないよう、ジョブの起動は待たずに戻る。

        Parameters
        ----------
        command : CreateMessageContentCommand
            メッセージ内容の生成要求。
        session : StreamSession
            `prepare_stream` で準備したメッセージ内容とストリームファイル。
        mode : StreamMode
            クライアントへ SSE を送る形式。

        Returns
        -------
        StreamRuntime
            SSE の送信に使う実行状態。
        """
        runtime = StreamRuntime(command=command, session=session, mode=mode)
        logger.info(
            "Streaming started: messageContentId=%s, mode=%s, streamFilePath=%s, "
            "tailPollMs=%d, resultPollMs=%d",
            session.message_content_id,
            mode,
            session.stream_file_path,
            self._settings.stream_tail_poll_interval_ms,
            self._settings.stream_result_poll_interval_ms,
        )
        self._spawn(self._start_waha_job(runtime))
        return runtime

    async def sse_events(self, runtime: StreamRuntime) -> AsyncIterator[str]:
        """キューに積まれた SSE をクライアントへ流す（SseEmitter 相当）。

        番兵（None）を受け取るか、移植元 SseEmitter と同じタイムアウトを過ぎたら
        終わる。タイムアウトは例外にせず警告ログを出して閉じる。切断・タイムアウトの
        後は SSE を積まないようにするが、生成処理自体はバックグラウンドで続く。

        Parameters
        ----------
        runtime : StreamRuntime
            対象のストリーミングの実行状態。

        Yields
        ------
        str
            SSE 形式の文字列。

        Raises
        ------
        asyncio.CancelledError
            クライアントの切断などでレスポンスの送信が取り消された場合（そのまま伝える）。
        """
        loop = asyncio.get_running_loop()
        deadline = (
            loop.time() + self._settings.stream_emitter_timeout_ms / MS_PER_SECOND
        )
        try:
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    raise TimeoutError
                item = await asyncio.wait_for(runtime.queue.get(), remaining)
                if item is None:
                    return
                yield item
        except TimeoutError:
            logger.warning(
                "SSE emitter timeout: messageContentId=%s, streamFilePath=%s, "
                "fileTerminal=%s, wahaStatus=%s",
                runtime.session.message_content_id,
                runtime.session.stream_file_path,
                runtime.file_terminal_reached,
                runtime.result_status,
            )
        finally:
            # 切断・タイムアウト後は送信しない（処理自体はバックグラウンドで続く）
            runtime.client_connected = False

    async def shutdown(self) -> None:
        """実行中のバックグラウンドタスクをすべて取り消し、終わるまで待つ。

        アプリの終了時に、生成処理が途中のまま残らないようにするために呼ぶ。
        タスクの例外は終了処理を止めないよう無視する。
        """
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _spawn(self, coro: Any) -> asyncio.Task[None]:
        """コルーチンをバックグラウンドタスクとして起動し、終わるまで参照を持つ。

        asyncio はタスクを弱参照でしか持たず、参照がないと途中で GC されることが
        あるため、終わるまで集合に入れておく。

        Parameters
        ----------
        coro : Any
            起動するコルーチン。

        Returns
        -------
        asyncio.Task[None]
            起動したタスク。
        """
        task: asyncio.Task[None] = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    # ------------------------------------------------------------------
    # Waha! ジョブ
    # ------------------------------------------------------------------
    _start_waha_job = message_stream_preparation._start_waha_job

    _upload_inputs = message_stream_preparation._upload_inputs

    _build_text_data = staticmethod(message_stream_preparation._build_text_data)

    # ------------------------------------------------------------------
    # ポーリング
    # ------------------------------------------------------------------
    _start_polling = message_stream_polling._start_polling

    _tail_loop = message_stream_polling._tail_loop

    _result_loop = message_stream_polling._result_loop

    _process_stream_file_read = message_stream_polling._process_stream_file_read

    _handle_stream_chunk = message_stream_polling._handle_stream_chunk

    # ------------------------------------------------------------------
    # 終了処理
    # ------------------------------------------------------------------
    _try_finalize = message_stream_finalization._try_finalize

    _drain_pending_stream_events = (
        message_stream_finalization._drain_pending_stream_events
    )

    _finalize_with_error = message_stream_finalization._finalize_with_error

    _cancel_other_poll_tasks = message_stream_finalization._cancel_other_poll_tasks

    _cleanup = message_stream_finalization._cleanup

    # ------------------------------------------------------------------
    # DB 更新
    # ------------------------------------------------------------------
    _update_message_content_success = (
        message_stream_finalization._update_message_content_success
    )

    _mark_message_content_error = (
        message_stream_finalization._mark_message_content_error
    )

    _to_response = staticmethod(message_stream_finalization._to_response)

    _persist_generated_library = message_stream_finalization._persist_generated_library

    # ------------------------------------------------------------------
    # SSE 送信
    # ------------------------------------------------------------------
    _send_event = staticmethod(message_stream_events._send_event)

    _send_raw = staticmethod(message_stream_events._send_raw)

    _close = staticmethod(message_stream_events._close)
