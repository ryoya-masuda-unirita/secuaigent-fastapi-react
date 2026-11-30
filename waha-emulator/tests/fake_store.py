"""単体テスト用の、メモリ上のワークフローの保存場所（DB の代わり。#652）。"""

import copy
from typing import Any

from waha_emulator.studio.db_store import ChangeAction, ServiceIdConflictError


class MemoryStore:
    """`WorkflowStore` の形をした、メモリ上の保存場所。

    DB と同じく、サービス ID は全体で一意にする（重なれば `ServiceIdConflictError`）。
    変更履歴も覚え、テストから確かめられるようにする。
    """

    def __init__(self, workflows: list[dict[str, Any]] | None = None) -> None:
        """最初から入れておくワークフローを受け取る（検証はしない。読み込みで確かめる）。

        Parameters
        ----------
        workflows : list[dict[str, Any]] | None
            ワークフローの定義（`id` を持つ JSON の値）。
        """
        self.data: dict[str, dict[str, Any]] = {}
        self.history: list[tuple[str, ChangeAction]] = []
        for workflow in workflows or []:
            self.data[str(workflow["id"])] = copy.deepcopy(workflow)

    def exists(self, graph_id: str) -> bool:
        """保存されているかを返す。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。

        Returns
        -------
        bool
            保存されていれば True。
        """
        return graph_id in self.data

    def load_all(self) -> list[tuple[str, Any]]:
        """保存されているワークフローを、ID の順にすべて読む。

        Returns
        -------
        list[tuple[str, Any]]
            （ワークフローの ID、定義の複製）。
        """
        return [(key, copy.deepcopy(self.data[key])) for key in sorted(self.data)]

    def write(self, graph_id: str, data: dict[str, Any]) -> None:
        """ワークフローを保存する（なければ作成・あれば更新）。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        data : dict[str, Any]
            保存する定義。

        Raises
        ------
        ServiceIdConflictError
            サービス ID が、別のワークフローと重なるとき（DB の一意制約の代わり）。
        """
        taken = {
            service_id
            for key, other in self.data.items()
            if key != graph_id
            for service_id in other.get("serviceIds", [])
        }
        duplicated = taken & set(data.get("serviceIds", []))
        if duplicated:
            raise ServiceIdConflictError(
                f"サービス ID {sorted(duplicated)} が重なります"
            )
        action = ChangeAction.UPDATE if graph_id in self.data else ChangeAction.CREATE
        self.data[graph_id] = copy.deepcopy(data)
        self.history.append((graph_id, action))

    def delete(self, graph_id: str) -> None:
        """ワークフローの保存を消す。なければ何もしない。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        """
        if self.data.pop(graph_id, None) is not None:
            self.history.append((graph_id, ChangeAction.DELETE))
