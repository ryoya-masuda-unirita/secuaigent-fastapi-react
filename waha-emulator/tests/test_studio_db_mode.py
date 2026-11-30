"""DB 保存のときの管理（平文の秘密の拒否・JSON ファイルの取り込み）のテスト（#644）。

実 DB は使わず、平文の秘密を拒むメモリ上の保存場所で代える。
"""

import copy
import json
import logging
from pathlib import Path
from typing import Any

import pytest

from tests.studio_support import RETRIEVAL_PROPERTIES, flow_data
from tests.test_studio_service import _factory, _Fixed
from waha_emulator.studio.db_store import ServiceIdConflictError, StoreDataError
from waha_emulator.studio.service import (
    MASK,
    StudioConflictError,
    StudioService,
    find_plaintext_secrets,
)
from waha_emulator.studio.store import ChangeAction, GraphStore
from waha_emulator.studio.validation import GraphError
from waha_emulator.workflows.registry import WorkflowRegistry

PLAINTEXT_KEY = "sk-plain-secret-value"
BEDROCK_PROPERTIES = {
    "VENDOR": "Bedrock",
    "URL": "https://bedrock.invalid/anthropic",
    "API_KEY": "${BEDROCK_API_KEY}",
    "MODEL_NAME": "anthropic.claude-haiku-4-5",
}
ENVIRON = {"BEDROCK_API_KEY": "key-from-env"}


class _MemoryDbStore:
    """DB の保存場所の代わり（平文の秘密を拒み、サービス ID の一意制約を真似る）。"""

    rejects_plaintext_secrets = True

    def __init__(self) -> None:
        """空の保存場所を作る。"""
        self.rows: dict[str, dict[str, Any]] = {}
        self.actions: list[tuple[str, ChangeAction | None]] = []
        self.deleted: set[str] = set()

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
        return graph_id in self.rows

    def known(self, graph_id: str) -> bool:
        """今あるか、以前に消したかを返す。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。

        Returns
        -------
        bool
            あるか、消したことがあれば True。
        """
        return graph_id in self.rows or graph_id in self.deleted

    def load_all(self) -> list[tuple[str, Any]]:
        """ID の順にすべて返す。

        Returns
        -------
        list[tuple[str, Any]]
            （ID、定義）。
        """
        return [(k, copy.deepcopy(v)) for k, v in sorted(self.rows.items())]

    def write(
        self, graph_id: str, data: dict[str, Any], *, action: ChangeAction | None = None
    ) -> None:
        """保存する。他のワークフローとサービス ID が重なれば弾く。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        data : dict[str, Any]
            定義。
        action : ChangeAction | None
            変更履歴の操作。

        Raises
        ------
        ServiceIdConflictError
            サービス ID が重なるとき。
        """
        for other_id, other in self.rows.items():
            if other_id != graph_id and set(other["serviceIds"]) & set(
                data["serviceIds"]
            ):
                raise ServiceIdConflictError("重なり")
        self.rows[graph_id] = copy.deepcopy(data)
        self.actions.append((graph_id, action))

    def delete(self, graph_id: str) -> None:
        """消す。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        """
        if self.rows.pop(graph_id, None) is not None:
            self.deleted.add(graph_id)


def _db_service(
    store: _MemoryDbStore | None = None,
) -> tuple[StudioService, _MemoryDbStore, WorkflowRegistry]:
    """DB 保存の代わりの保存場所で、管理を作る。

    Parameters
    ----------
    store : _MemoryDbStore | None
        保存場所。None なら空のものを作る。

    Returns
    -------
    tuple[StudioService, _MemoryDbStore, WorkflowRegistry]
        管理・保存場所・レジストリ。
    """
    store = store or _MemoryDbStore()
    registry = WorkflowRegistry(_Fixed("default"), {})
    return StudioService(store, registry, _factory, ENVIRON), store, registry


def _write_file(directory: Path, data: dict[str, Any], name: str | None = None) -> None:
    """取り込み元のディレクトリに JSON ファイルを書く。

    Parameters
    ----------
    directory : Path
        ディレクトリ。
    data : dict[str, Any]
        定義。
    name : str | None
        ファイル名（拡張子なし）。None なら定義の id。
    """
    path = directory / f"{name or data['id']}.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_db_store_rejects_plaintext_secret_on_create_update_validate() -> None:
    """DB 保存では、平文の API_KEY を作成・更新・検証のどれでも 400（GraphError）にし、値は示さないこと"""
    service, store, _ = _db_service()
    plain = flow_data(
        "wf-1", properties={**BEDROCK_PROPERTIES, "API_KEY": PLAINTEXT_KEY}
    )

    for call in (service.create, service.validate):
        with pytest.raises(GraphError) as error:
            call(plain)
        assert "ノード「draft」の API_KEY" in str(error.value)
        assert PLAINTEXT_KEY not in str(error.value)
    assert store.rows == {}

    service.create(flow_data("wf-1", properties=BEDROCK_PROPERTIES))
    with pytest.raises(GraphError, match="API_KEY"):
        service.update("wf-1", plain)
    assert (
        store.rows["wf-1"]["nodes"][1]["config"]["properties"]["API_KEY"]
        == "${BEDROCK_API_KEY}"
    )


def test_db_store_accepts_env_reference_secret() -> None:
    """DB 保存でも、`${環境変数}` の参照だけの API_KEY は保存でき、そのまま DB に入ること"""
    service, store, _ = _db_service()

    service.create(flow_data("polish", properties=BEDROCK_PROPERTIES))

    saved = store.rows["polish"]["nodes"][1]["config"]["properties"]
    assert saved["API_KEY"] == "${BEDROCK_API_KEY}"
    assert store.actions == [("polish", None)]


def test_db_store_allows_echo_api_key_but_not_other_secrets() -> None:
    """Echo のノードの API_KEY（ダミー）は許すが、同じノードの VDB_PASSWORD の平文は弾くこと"""
    service, _, _ = _db_service()

    service.create(flow_data("echo-only"))
    with pytest.raises(GraphError, match="ノード「ret」の VDB_PASSWORD"):
        service.create(flow_data("with-retrieval", retrieval=True))


def test_db_store_keeps_masked_echo_key_on_update() -> None:
    """取得で伏せた Echo の API_KEY をそのまま送り返しても、更新できること"""
    service, store, _ = _db_service()
    service.create(flow_data("wf-1"))
    fetched = service.get("wf-1")
    assert fetched["nodes"][1]["config"]["properties"]["API_KEY"] == MASK

    service.update("wf-1", fetched)

    assert store.rows["wf-1"]["nodes"][1]["config"]["properties"]["API_KEY"] == "echo"


def test_db_store_conflict_from_unique_constraint_is_409() -> None:
    """DB の一意制約でサービス ID が弾かれたら StudioConflictError（409）になること"""
    store = _MemoryDbStore()
    store.rows["other"] = flow_data("other", service_ids=["shared"])
    service, _, _ = _db_service(store)

    with pytest.raises(StudioConflictError):
        service.create(flow_data("wf-1", service_ids=["shared"]))


def test_file_store_still_accepts_plaintext_secret(tmp_path: Path) -> None:
    """ファイル保存は従来どおり、平文の API_KEY も保存できること"""
    registry = WorkflowRegistry(_Fixed("default"), {})
    service = StudioService(GraphStore(tmp_path), registry, _factory, {})

    service.create(
        flow_data("wf-1", properties={**BEDROCK_PROPERTIES, "API_KEY": PLAINTEXT_KEY})
    )

    assert (tmp_path / "wf-1.json").is_file()


def test_find_plaintext_secrets_lists_node_and_name() -> None:
    """平文の秘密を（ノード、名前）で返し、参照・Echo のキー・秘密でない名前は含めないこと"""
    data = flow_data("wf-1", retrieval=True)
    data["nodes"][1]["config"]["properties"]["VDB_PASSWORD"] = "${VDB_PASSWORD}"
    data["nodes"][2]["config"]["properties"]["CLIENT_SECRET"] = "plain"

    assert find_plaintext_secrets(data) == [("draft", "CLIENT_SECRET")]
    assert find_plaintext_secrets({"nodes": "broken"}) == []
    assert find_plaintext_secrets(RETRIEVAL_PROPERTIES) == []


def test_import_files_adds_missing_workflows(tmp_path: Path) -> None:
    """DB にない id のファイルを取り込み、読み込むとサービス ID で呼べること"""
    _write_file(tmp_path, flow_data("sample-echo"))
    _write_file(tmp_path, flow_data("my-flow", properties=BEDROCK_PROPERTIES))
    service, store, registry = _db_service()

    imported = service.import_files(GraphStore(tmp_path))
    service.load()

    assert imported == 2
    assert sorted(store.rows) == ["my-flow", "sample-echo"]
    assert store.actions == [
        ("my-flow", ChangeAction.IMPORT),
        ("sample-echo", ChangeAction.IMPORT),
    ]
    assert registry.resolve("my-flow", {}) is not None
    assert [w["id"] for w in service.list_workflows()] == ["my-flow", "sample-echo"]


def test_import_files_skips_existing_invalid_and_plaintext(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """DB にある id・不正な定義・平文の秘密・サービス ID の重なり・id の食い違いは読み飛ばし、値をログに出さないこと"""
    store = _MemoryDbStore()
    store.rows["kept"] = flow_data("kept", service_ids=["taken"])
    _write_file(tmp_path, flow_data("kept", service_ids=["changed"]))
    broken = flow_data("broken")
    broken["edges"] = []
    _write_file(tmp_path, broken)
    _write_file(
        tmp_path,
        flow_data("plain", properties={**BEDROCK_PROPERTIES, "API_KEY": PLAINTEXT_KEY}),
    )
    _write_file(tmp_path, flow_data("dup", service_ids=["taken"]))
    _write_file(tmp_path, flow_data("inner-id"), name="file-name")
    service, _, _ = _db_service(store)

    with caplog.at_level(logging.INFO):
        imported = service.import_files(GraphStore(tmp_path))

    assert imported == 0
    assert sorted(store.rows) == ["kept"]
    assert store.rows["kept"]["serviceIds"] == ["taken"]
    for graph_id in ("kept", "broken", "plain", "dup", "file-name"):
        assert f"id={graph_id}" in caplog.text
    assert PLAINTEXT_KEY not in caplog.text
    assert (tmp_path / "plain.json").is_file()


def test_import_files_is_idempotent(tmp_path: Path) -> None:
    """2 回取り込んでも、2 回目は何も足さないこと"""
    _write_file(tmp_path, flow_data("wf-1"))
    service, store, _ = _db_service()

    assert service.import_files(GraphStore(tmp_path)) == 1
    assert service.import_files(GraphStore(tmp_path)) == 0
    assert len(store.actions) == 1


def test_import_files_does_not_restore_deleted_workflow(tmp_path: Path) -> None:
    """エディターで消したワークフローは、ファイルが残っていても取り込み直さないこと"""
    _write_file(tmp_path, flow_data("wf-1"))
    service, store, _ = _db_service()
    service.import_files(GraphStore(tmp_path))
    service.load()
    service.delete("wf-1")

    assert service.import_files(GraphStore(tmp_path)) == 0
    assert store.rows == {}


def test_import_files_skips_value_the_store_rejects(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """保存場所が値を受け付けない（DB に入らない文字など）ファイルは読み飛ばし、他は取り込むこと"""

    class _RejectingStore(_MemoryDbStore):
        """特定の id だけ、DB に入らない値として弾く保存場所。"""

        def write(
            self,
            graph_id: str,
            data: dict[str, Any],
            *,
            action: ChangeAction | None = None,
        ) -> None:
            """bad だけ StoreDataError にする。

            Parameters
            ----------
            graph_id : str
                ワークフローの ID。
            data : dict[str, Any]
                定義。
            action : ChangeAction | None
                変更履歴の操作。

            Raises
            ------
            StoreDataError
                id が bad のとき。
            """
            if graph_id == "bad":
                raise StoreDataError("定義を DB に保存できません: 22P05")
            super().write(graph_id, data, action=action)

    _write_file(tmp_path, flow_data("bad"))
    _write_file(tmp_path, flow_data("good"))
    service, store, _ = _db_service(_RejectingStore())

    assert service.import_files(GraphStore(tmp_path)) == 1
    assert sorted(store.rows) == ["good"]
    assert "id=bad" in caplog.text


def test_db_store_allows_empty_secret_value() -> None:
    """空の秘密の値（キーの要らないベンダー）は平文とみなさないこと"""
    data = flow_data("wf-1", properties={**BEDROCK_PROPERTIES, "API_KEY": ""})
    data["nodes"][1]["config"]["properties"]["TOKEN"] = None

    assert find_plaintext_secrets(data) == []
