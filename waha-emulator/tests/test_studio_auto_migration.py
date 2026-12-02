"""保存済み版 3 の移行と競合時の保護。"""

import copy
import logging
import os
from typing import Any

import pytest

from tests.fake_store import MemoryStore
from tests.studio_support import flow_data
from waha_emulator.workflows.db_store import ChangeAction
from waha_emulator.workflows.engine import FlowWorkflow
from waha_emulator.workflows.service import RunInputs, StudioService
from waha_emulator.workflows.service_ids import WorkflowKind


def _service(store: MemoryStore) -> StudioService:
    return StudioService(store, environ=os.environ)


async def test_load_migrates_once_and_preserves_identity_and_execution() -> None:
    """旧データを一度だけ永続化し、呼出し元・接続設定・実行結果を保つ。"""
    original = flow_data("wf-1", service_ids=["my-service"])
    store = MemoryStore()
    store.create("wf-1", original)
    service = _service(store)
    service.load()
    assert store.data["wf-1"]["version"] == 5
    assert store.data["wf-1"]["serviceIds"] == original["serviceIds"]
    assert store.history == [
        ("wf-1", ChangeAction.CREATE),
        ("wf-1", ChangeAction.UPDATE),
    ]
    assert service.get("wf-1")["version"] == 5
    assert isinstance(service.resolve("my-service", WorkflowKind.CHAT)[0], FlowWorkflow)
    assert (await service.run("wf-1", RunInputs(question="質問")))["error"] is None
    _service(store).load()
    assert len(store.history) == 2


class _ConcurrentUpdateStore(MemoryStore):
    """1 回目の比較更新の直前に、別の利用者の更新を再現する。"""

    def __init__(self, original: dict[str, Any]) -> None:
        super().__init__([original])
        self.conflicted = False

    def migrate_if_unchanged(
        self, graph_id: str, expected: dict[str, Any], migrated: dict[str, Any]
    ) -> bool:
        if not self.conflicted:
            self.conflicted = True
            edited = copy.deepcopy(expected)
            edited["name"] = "別の利用者が更新"
            edited["serviceIds"] = ["new-service"]
            self.update(graph_id, edited, self.revisions[graph_id])
        return super().migrate_if_unchanged(graph_id, expected, migrated)


def test_conflicting_update_is_reloaded_and_not_overwritten() -> None:
    """並行更新があれば最新定義を読み直してから移行し、その変更を残す。"""
    store = _ConcurrentUpdateStore(flow_data("wf-1", service_ids=["old-service"]))
    service = _service(store)
    service.load()
    assert store.data["wf-1"]["version"] == 5
    assert store.data["wf-1"]["name"] == "別の利用者が更新"
    assert store.data["wf-1"]["serviceIds"] == ["new-service"]
    assert isinstance(
        service.resolve("new-service", WorkflowKind.CHAT)[0], FlowWorkflow
    )
    assert len(store.history) == 2


class _FailingMigrationStore(MemoryStore):
    def migrate_if_unchanged(
        self, graph_id: str, expected: dict[str, Any], migrated: dict[str, Any]
    ) -> bool:
        raise RuntimeError("simulated storage failure")


def test_migration_failure_does_not_activate_or_change_old_definition() -> None:
    """永続化が失敗したら起動処理を失敗させ、旧定義と登録を保持する。"""
    original = flow_data("wf-1")
    store = _FailingMigrationStore([original])
    service = _service(store)
    with pytest.raises(RuntimeError, match="simulated storage failure"):
        service.load()
    assert store.data["wf-1"] == original
    assert store.history == []
    assert service.list_workflows() == []


def test_plaintext_secret_is_not_copied_to_history_or_exposed(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """既存の平文秘密は DB を書き換えず、表示時に伏せてメモリ上だけ移行する。"""
    original = flow_data("wf-1")
    properties = original["nodes"][1]["config"]["properties"]
    properties.update(VENDOR="OpenAI", API_KEY="private-legacy-key")
    store = MemoryStore([original])
    service = _service(store)
    with caplog.at_level(logging.WARNING):
        service.load()
    assert store.data["wf-1"] == original
    assert not store.history
    displayed = service.get("wf-1")
    assert displayed["version"] == 5
    assert displayed["nodes"][1]["config"]["properties"]["API_KEY"] == "********"
    assert "private-legacy-key" not in caplog.text
    assert "migration not persisted" in caplog.text
    assert "環境変数" in service.list_workflows()[0]["migrationWarning"]

    monkeypatch.setenv("OPENAI_API_KEY", "test-only-key")
    displayed["nodes"][1]["config"]["properties"]["API_KEY"] = "${OPENAI_API_KEY}"
    service.update("wf-1", displayed)
    assert store.data["wf-1"]["version"] == 5
    assert (
        store.data["wf-1"]["nodes"][1]["config"]["properties"]["API_KEY"]
        == "${OPENAI_API_KEY}"
    )
    assert "migrationWarning" not in service.list_workflows()[0]


async def test_api_exposes_pending_migration_without_exposing_secret() -> None:
    """永続化できない旧定義は一覧で修正方法を知らせ、秘密値は返さない。"""
    from tests.conftest import running_emulator

    original = flow_data("wf-1")
    original["nodes"][1]["config"]["properties"].update(
        VENDOR="OpenAI", API_KEY="private-legacy-key"
    )
    async with running_emulator(workflows=[original]) as (_, client):
        listed = await client.get("/admin/workflows")
        assert listed.status_code == 200
        assert "環境変数" in listed.json()[0]["migrationWarning"]
        assert "private-legacy-key" not in listed.text
        fetched = await client.get("/admin/workflows/wf-1")
        assert fetched.json()["version"] == 5
        assert "private-legacy-key" not in fetched.text


async def test_v4_edges_migrate_to_v5_inputs_without_changing_execution() -> None:
    """版4の線は同じ入力参照になり、実行結果が変わらない。"""
    from waha_emulator.workflows.flow_migration import migrate_to_v5, migrate_v3

    old = migrate_v3(flow_data("wf-1"))
    store = MemoryStore()
    service = _service(store)
    service.create(old)
    baseline = await service.run("wf-1", RunInputs(question="質問"))
    migrated = migrate_to_v5(old)
    assert migrated["version"] == 5
    assert all(edge["kind"] == "control" for edge in migrated["edges"])
    for edge in old["edges"]:
        if edge["kind"] == "data":
            target = next(
                node for node in migrated["nodes"] if node["id"] == edge["target"]
            )
            assert target["inputs"][edge["targetHandle"]] == {
                "nodeId": edge["source"],
                "portId": edge["sourceHandle"],
            }
    restarted = _service(store)
    restarted.load()
    assert store.data["wf-1"] == migrated
    assert await restarted.run("wf-1", RunInputs(question="質問")) == baseline


def test_v5_rejects_input_reference_to_deleted_node() -> None:
    """削除後に残った参照は、別のノードに付け替えず拒否する。"""
    from waha_emulator.workflows.flow import parse_flow
    from waha_emulator.workflows.flow_migration import migrate_to_v5
    from waha_emulator.workflows.validation import GraphError

    definition = migrate_to_v5(flow_data("wf-1"))
    next(node for node in definition["nodes"] if node["type"] == "llm")["inputs"] = {
        "text": {"nodeId": "deleted", "portId": "answer"},
    }
    with pytest.raises(GraphError, match="ノードが存在しません"):
        parse_flow(definition)
