"""メッセージストリーミングの処理。"""

from __future__ import annotations

import logging
from typing import Any

from app.schemas.sse import (
    format_sse_data,
    to_sse,
)
from app.services.message_stream_state import StreamRuntime

logger = logging.getLogger(__name__)


def _send_event(runtime: StreamRuntime, event: dict[str, Any]) -> None:
    """イベントを SSE 形式にしてクライアントへの送信キューに積む。

    クライアントが切断していれば積まない。

    Parameters
    ----------
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    event : dict[str, Any]
        送るイベント（JSON にする）。
    """
    if runtime.client_connected:
        runtime.queue.put_nowait(to_sse(event))


def _send_raw(runtime: StreamRuntime, json_payload: str) -> None:
    """ストリームファイルの JSON をそのまま SSE の data にしてキューに積む。

    Waha! が書いたイベントを加工せずに中継するために使う。クライアントが
    切断していれば積まない。

    Parameters
    ----------
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    json_payload : str
        `data:` に入れる JSON 文字列。
    """
    if runtime.client_connected:
        runtime.queue.put_nowait(format_sse_data(json_payload))


def _close(runtime: StreamRuntime) -> None:
    """積んだイベントを流し切った後にレスポンスを閉じるため、番兵を入れる。

    キューは上限なしのため put_nowait は失敗しない。切断後でも、待っている
    `sse_events` を終わらせるために必ず入れる。

    Parameters
    ----------
    runtime : StreamRuntime
        対象のストリーミングの実行状態。
    """
    # 積んだイベントを流し切った後にレスポンスを閉じるため、番兵を入れる
    # （キューは上限なしのため put_nowait は失敗しない）
    runtime.queue.put_nowait(None)
