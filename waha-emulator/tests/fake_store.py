"""単体テスト用の、メモリ上のワークフローの保存場所（DB の代わり。#652）。"""

import copy
import json
from typing import Any

from waha_emulator.workflows.db_store import (
    ChangeAction,
    RevisionConflictError,
    ServiceIdConflictError,
)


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
        self.revisions: dict[str, int] = {}
        self.history: list[tuple[str, ChangeAction]] = []
        for workflow in workflows or []:
            self.data[str(workflow["id"])] = copy.deepcopy(workflow)
            self.revisions[str(workflow["id"])] = 1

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

    def load_one(self, graph_id: str) -> Any | None:
        """保存中の定義の複製を返す。"""
        return copy.deepcopy(self.data.get(graph_id))

    def load_one_with_revision(self, graph_id: str) -> tuple[Any, int] | None:
        """保存中の定義の複製とrevisionを返す。"""
        data = self.data.get(graph_id)
        if data is None:
            return None
        return copy.deepcopy(data), self.revisions[graph_id]

    def migrate_if_unchanged(
        self, graph_id: str, expected: dict[str, Any], migrated: dict[str, Any]
    ) -> bool:
        """同じ内容が残っているときだけ移行する。"""
        if (
            expected.get("id") != graph_id
            or migrated.get("id") != graph_id
            or expected.get("name") != migrated.get("name")
            or expected.get("serviceIds") != migrated.get("serviceIds")
        ):
            raise ValueError("移行時に id・名前・サービス ID は変更できません")
        if graph_id not in self.data or json.dumps(
            self.data[graph_id], sort_keys=True
        ) != json.dumps(expected, sort_keys=True):
            return False
        self.data[graph_id] = copy.deepcopy(migrated)
        self.revisions[graph_id] += 1
        self.history.append((graph_id, ChangeAction.UPDATE))
        return True

    def create(self, graph_id: str, data: dict[str, Any]) -> int:
        """ワークフローを新規作成する。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        data : dict[str, Any]
            保存する定義。
        Returns
        -------
        int
            保存後のrevision。

        Raises
        ------
        ServiceIdConflictError
            サービス ID が、別のワークフローと重なるとき（DB の一意制約の代わり）。
        RevisionConflictError
            期待revisionと現在値が一致しないとき。
        """
        if graph_id in self.data:
            raise ServiceIdConflictError(f"id「{graph_id}」は、すでにあります")
        self._check_service_ids(graph_id, data)
        self.data[graph_id] = copy.deepcopy(data)
        self.revisions[graph_id] = 1
        self.history.append((graph_id, ChangeAction.CREATE))
        return 1

    def update(
        self, graph_id: str, data: dict[str, Any], expected_revision: int
    ) -> int:
        """revisionが一致する既存ワークフローを更新する。"""
        if self.revisions.get(graph_id) != expected_revision:
            raise RevisionConflictError(graph_id)
        self._check_service_ids(graph_id, data)
        self.data[graph_id] = copy.deepcopy(data)
        self.revisions[graph_id] += 1
        self.history.append((graph_id, ChangeAction.UPDATE))
        return self.revisions[graph_id]

    def _check_service_ids(self, graph_id: str, data: dict[str, Any]) -> None:
        """別ワークフローとのサービスID重複を確認する。"""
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

    def delete(self, graph_id: str) -> None:
        """ワークフローの保存を消す。なければ何もしない。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        """
        if self.data.pop(graph_id, None) is not None:
            self.revisions.pop(graph_id, None)
            self.history.append((graph_id, ChangeAction.DELETE))
