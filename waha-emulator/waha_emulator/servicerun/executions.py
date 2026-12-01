"""server-local から呼ばれた最近の実行の記録（#642）。

画面の「サービス ID を調べる」で、どのサービス ID がどのワークフローで動いたかを見せる。
再起動で消える（メモリに上限付きで持つ）。
"""

import threading
from collections import deque
from datetime import UTC, datetime
from typing import Any

from waha_emulator.workflows.service_ids import Resolution, WorkflowKind

# 最近の呼び出しを覚えておく数（検証用の道具のため、メモリに上限付きで持つ）
EXECUTION_LOG_SIZE = 100


class ExecutionLog:
    """server-local から呼ばれた最近の実行（新しいものから上限まで）。

    servicerun（イベントループ）と管理用 API から触るため、ロックで守る。
    """

    def __init__(self, size: int = EXECUTION_LOG_SIZE) -> None:
        """覚えておく数を受け取る。

        Parameters
        ----------
        size : int
            覚えておく数。超えたら古いものから捨てる。
        """
        self._entries: deque[dict[str, Any]] = deque(maxlen=size)
        self._lock = threading.Lock()

    def record(self, resolution: Resolution, kind: WorkflowKind) -> None:
        """1 回の呼び出しを記録する。

        Parameters
        ----------
        resolution : Resolution
            どのワークフローで動いたか（登録がない・種類が違うときは、その理由）。
        kind : WorkflowKind
            呼び出しの種類（チャット・学習・同期・削除）。
        """
        info = resolution.info
        entry = {
            "at": datetime.now(UTC).isoformat(),
            "serviceId": resolution.service_id,
            "kind": kind.value,
            "source": resolution.source.value,
            "pattern": resolution.pattern,
            "workflowId": info.workflow_id if info else None,
            "workflowName": info.workflow_name if info else None,
            "error": resolution.error,
        }
        with self._lock:
            self._entries.append(entry)

    def recent(self) -> list[dict[str, Any]]:
        """最近の呼び出しを、新しい順に返す。

        Returns
        -------
        list[dict[str, Any]]
            at（UTC の ISO 8601）・serviceId・kind・source・pattern・workflowId・
            workflowName・error。
        """
        with self._lock:
            return list(reversed(self._entries))
