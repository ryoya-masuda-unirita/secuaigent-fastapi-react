"""ワークフローの管理（作成・更新・削除・読み込み・試し実行・サービス ID → ワークフロー）のテスト。"""

import logging
import os
from typing import Any

import pytest

from tests.fake_store import MemoryStore
from tests.studio_support import (
    catch_all_echo_flow,
    chat_flow_data,
    embedding_flow_data,
    flow_data,
    rag_check_flow_data,
)
from waha_emulator.errors import EmulatorError
from waha_emulator.workflows.context import RuntimeDeps, Workflow
from waha_emulator.workflows.db_store import ChangeAction
from waha_emulator.workflows.engine import FlowWorkflow
from waha_emulator.workflows.service import (
    MASK,
    FailingWorkflow,
    RunInputs,
    StudioConflictError,
    StudioNotFoundError,
    StudioRevisionConflictError,
    StudioRunError,
    StudioService,
    mask_secrets,
)
from waha_emulator.workflows.service_ids import MatchSource, WorkflowKind
from waha_emulator.workflows.validation import GraphError

ECHO_WITH_SECRET = {
    "VENDOR": "Echo",
    "URL": "http://echo.invalid",
    "API_KEY": "real-secret",
    "MODEL_NAME": "echo",
}


class _FakeRows:
    """偽の接続の問い合わせ結果。"""

    def __init__(self, rows: list[tuple[str, str, str]]) -> None:
        """返す行を受け取る。

        Parameters
        ----------
        rows : list[tuple[str, str, str]]
            行。
        """
        self._rows = rows

    def fetchall(self) -> list[tuple[str, str, str]]:
        """行を返す。

        Returns
        -------
        list[tuple[str, str, str]]
            行。
        """
        return self._rows


class _FakeConnection:
    """ベクトル DB の代わり。同期の SELECT に決めた行を返し、SQL を記録する。"""

    def __init__(self, rows: list[tuple[str, str, str]] | None = None) -> None:
        """返す行を受け取る。

        Parameters
        ----------
        rows : list[tuple[str, str, str]] | None
            同期で返す行。
        """
        self.rows = rows or []
        self.queries: list[str] = []

    def execute(self, query: str, params: object = None) -> _FakeRows:
        """SQL を記録して、決めた行を返す。

        Parameters
        ----------
        query : str
            SQL。
        params : object
            使わない。

        Returns
        -------
        _FakeRows
            問い合わせ結果。
        """
        self.queries.append(query)
        return _FakeRows(self.rows)

    def close(self) -> None:
        """何もしない。"""


def _service(
    store: MemoryStore | None = None, connection: _FakeConnection | None = None
) -> StudioService:
    """メモリ上の保存場所で、ワークフローの管理を作る。

    Parameters
    ----------
    store : MemoryStore | None
        保存場所。None なら空。
    connection : _FakeConnection | None
        削除・同期で使う偽のベクトル DB。

    Returns
    -------
    StudioService
        管理。
    """
    deps = RuntimeDeps()
    if connection is not None:
        deps = RuntimeDeps(connection_opener=lambda config: connection)
    return StudioService(store or MemoryStore(), deps, environ=os.environ)


def _resolved(
    service: StudioService, service_id: str, kind: WorkflowKind = WorkflowKind.CHAT
) -> Workflow:
    """サービス ID と呼び出しの種類に当たるワークフローを返す。

    Parameters
    ----------
    service : StudioService
        管理。
    service_id : str
        サービス ID。
    kind : WorkflowKind
        呼び出しの種類。

    Returns
    -------
    Workflow
        ワークフロー（登録がなければ失敗するワークフロー）。
    """
    workflow, _ = service.resolve(service_id, kind)
    return workflow


def test_service_create_registers_service_ids() -> None:
    """作成した直後に、サービス ID でそのワークフローが選ばれ、一覧に種類も出ること"""
    service = _service()

    service.create(flow_data("wf-1", service_ids=["a", "b"]))

    assert isinstance(_resolved(service, "a"), FlowWorkflow)
    assert isinstance(_resolved(service, "b"), FlowWorkflow)
    assert service.list_workflows() == [
        {"id": "wf-1", "name": "推敲 wf-1", "serviceIds": ["a", "b"], "kind": "chat"}
    ]


def test_service_lists_embedding_kind() -> None:
    """学習・同期・削除のワークフローは、一覧の種類がその operation になること"""
    service = _service()
    for operation in ("learn", "sync", "delete"):
        service.create(embedding_flow_data(f"kb-{operation}", operation))

    assert {w["id"]: w["kind"] for w in service.list_workflows()} == {
        "kb-delete": "delete",
        "kb-learn": "learn",
        "kb-sync": "sync",
    }


def test_service_create_rejects_invalid_definition() -> None:
    """不正な定義は保存も登録もしないこと"""
    store = MemoryStore()
    service = _service(store)
    data = flow_data("wf-1")
    data["edges"] = []

    with pytest.raises(GraphError):
        service.create(data)

    assert service.list_workflows() == []
    assert store.data == {}
    assert isinstance(_resolved(service, "wf-1"), FailingWorkflow)


def test_service_rejects_duplicate_id() -> None:
    """同じ id で作ると競合になり、元の定義が変わらないこと"""
    service = _service()
    service.create(flow_data("wf-1"))

    with pytest.raises(StudioConflictError, match="wf-1"):
        service.create(flow_data("wf-1", service_ids=["other"]))

    assert service.get("wf-1")["serviceIds"] == ["wf-1"]


class _ConcurrentCreateStore(MemoryStore):
    """存在確認の直後に、別プロセスの作成が完了した状況を再現する。"""

    def exists(self, graph_id: str) -> bool:
        """初回の存在確認では競合作成を割り込ませたうえで False を返す。"""
        if graph_id not in self.data:
            super().create(
                graph_id, flow_data(graph_id, service_ids=["concurrent-winner"])
            )
            return False
        return super().exists(graph_id)


def test_service_concurrent_create_keeps_first_definition() -> None:
    """存在確認後に同じIDが作られても、後続を競合にして先行定義を上書きしないこと"""
    store = _ConcurrentCreateStore()
    service = _service(store)

    with pytest.raises(StudioConflictError, match="すでにあります"):
        service.create(flow_data("wf-1", service_ids=["late-writer"]))

    assert store.data["wf-1"]["serviceIds"] == ["concurrent-winner"]
    assert store.revisions == {"wf-1": 1}
    assert store.history == [("wf-1", ChangeAction.CREATE)]
    assert service.list_workflows() == []
    assert isinstance(_resolved(service, "late-writer"), FailingWorkflow)


def test_service_rejects_duplicate_service_id() -> None:
    """他のワークフローと同じサービス ID は競合になり、保存も登録も変わらないこと"""
    store = MemoryStore()
    service = _service(store)
    service.create(flow_data("wf-1", service_ids=["svc"]))

    with pytest.raises(StudioConflictError, match="svc"):
        service.create(flow_data("wf-2", service_ids=["svc"]))

    assert list(store.data) == ["wf-1"]
    assert [w["id"] for w in service.list_workflows()] == ["wf-1"]
    assert isinstance(_resolved(service, "svc"), FlowWorkflow)


def test_service_rejects_second_catch_all() -> None:
    """受け皿（*）は 1 つだけで、2 つ目は競合になること"""
    service = _service()
    service.create(catch_all_echo_flow())

    with pytest.raises(StudioConflictError, match=r"\*"):
        service.create(chat_flow_data("other", service_ids=["*"]))


def test_service_update_replaces_service_ids() -> None:
    """更新で外したサービス ID が呼べなくなり、増やしたものが呼べること"""
    service = _service()
    service.create(flow_data("wf-1", service_ids=["old"]))

    service.update("wf-1", flow_data("wf-1", service_ids=["new"]))

    assert isinstance(_resolved(service, "old"), FailingWorkflow)
    assert isinstance(_resolved(service, "new"), FlowWorkflow)


def test_service_rejects_stale_revision_without_replacing_active_workflow() -> None:
    """古いrevisionの更新は保存も実行用キャッシュも上書きしないこと"""
    store = MemoryStore()
    service = _service(store)
    created = service.create(flow_data("wf-1", service_ids=["original"]))
    assert created["revision"] == 1

    first = service.update(
        "wf-1", flow_data("wf-1", service_ids=["first"]), expected_revision=1
    )
    assert first["revision"] == 2
    with pytest.raises(StudioRevisionConflictError):
        service.update(
            "wf-1", flow_data("wf-1", service_ids=["stale"]), expected_revision=1
        )

    assert service.get("wf-1")["serviceIds"] == ["first"]
    assert isinstance(_resolved(service, "first"), FlowWorkflow)
    assert isinstance(_resolved(service, "stale"), FailingWorkflow)


def test_service_update_unknown_id_is_not_found() -> None:
    """ないワークフローの更新は、見つからないエラーになること"""
    with pytest.raises(StudioNotFoundError):
        _service().update("none", flow_data("none"))


def test_service_update_rejects_id_mismatch() -> None:
    """本文の id がパスの id と違うと弾き、元の定義が残ること"""
    service = _service()
    service.create(flow_data("wf-1"))

    with pytest.raises(GraphError, match="id が"):
        service.update("wf-1", flow_data("wf-2"))

    assert service.get("wf-1")["id"] == "wf-1"


def test_service_update_keeps_old_on_invalid_definition() -> None:
    """不正な定義での更新は、元の保存と登録を変えないこと"""
    service = _service()
    service.create(flow_data("wf-1", service_ids=["svc"]))
    broken = flow_data("wf-1", service_ids=["svc2"])
    broken["edges"] = []

    with pytest.raises(GraphError):
        service.update("wf-1", broken)

    assert service.get("wf-1")["serviceIds"] == ["svc"]
    assert isinstance(_resolved(service, "svc"), FlowWorkflow)


def test_service_delete_falls_back_to_catch_all() -> None:
    """削除すると、そのサービス ID のチャットは受け皿（*）で動き、保存場所からも消えること"""
    store = MemoryStore([catch_all_echo_flow()])
    service = _service(store)
    service.load()
    service.create(flow_data("wf-1", service_ids=["shared"]))
    _, before = service.resolve("shared", WorkflowKind.CHAT)

    service.delete("wf-1")
    _, after = service.resolve("shared", WorkflowKind.CHAT)

    assert before.source == MatchSource.EXACT
    assert after.source == MatchSource.CATCH_ALL
    assert list(store.data) == ["default"]
    assert ("wf-1", ChangeAction.DELETE) in store.history


def test_service_delete_unknown_id_is_not_found() -> None:
    """ないワークフローの削除は、見つからないエラーになること"""
    with pytest.raises(StudioNotFoundError):
        _service().delete("none")


def test_service_does_not_mask_environment_reference() -> None:
    """`${名前}` だけの値は、秘密ではないので伏せないこと"""
    service = StudioService(MemoryStore(), environ={"KEY": "k"})
    properties = {**ECHO_WITH_SECRET, "API_KEY": "${KEY}"}

    service.create(flow_data("wf-1", properties=properties))

    draft = next(n for n in service.get("wf-1")["nodes"] if n["id"] == "draft")
    assert draft["config"]["properties"]["API_KEY"] == "${KEY}"


def test_service_update_rejects_masked_value_without_stored_one() -> None:
    """伏せた値のまま送られたが、引き継ぐ保存済みの値がないと弾くこと"""
    service = _service()
    service.create(flow_data("wf-1"))
    data = flow_data("wf-1")
    for node in data["nodes"]:
        if node["id"] == "draft":
            node["config"]["properties"]["PROXY_PASSWORD"] = MASK

    with pytest.raises(GraphError, match="伏せた値のまま"):
        service.update("wf-1", data)


@pytest.mark.parametrize("method", ["create", "validate"])
def test_service_always_rejects_plaintext_secret(method: str) -> None:
    """Echo 以外の API キー・ベクトル DB のパスワードの平文は、作成・検証で弾くこと"""
    service = _service()
    data = rag_check_flow_data()
    ret = next(n for n in data["nodes"] if n["id"] == "ret")
    ret["config"]["properties"]["VDB_PASSWORD"] = "password"

    with pytest.raises(GraphError, match="ノード「ret」の VDB_PASSWORD は平文"):
        getattr(service, method)(data)


def test_service_validate_does_not_save() -> None:
    """検証だけでは、保存も登録もしないこと。重複は検証でも分かること"""
    store = MemoryStore()
    service = _service(store)
    service.create(flow_data("wf-1", service_ids=["svc"]))

    service.validate(flow_data("wf-2"))
    with pytest.raises(StudioConflictError):
        service.validate(flow_data("wf-2", service_ids=["svc"]))

    assert list(store.data) == ["wf-1"]
    assert isinstance(_resolved(service, "wf-2"), FailingWorkflow)


def test_service_validate_accepts_own_service_ids() -> None:
    """保存済みワークフロー自身のサービス ID は、例外を出さずに検証できること。"""
    service = _service()
    service.create(flow_data("wf-1", service_ids=["svc"]))

    service.validate(flow_data("wf-1", service_ids=["svc"]))


def test_service_load_registers_saved_workflows() -> None:
    """起動時の読み込みで、保存済みのワークフローが呼べるようになること"""
    store = MemoryStore()
    _service(store).create(flow_data("wf-1", service_ids=["svc"]))

    second = _service(store)
    second.load()

    assert isinstance(_resolved(second, "svc"), FlowWorkflow)
    assert second.get("wf-1")["id"] == "wf-1"


def test_service_load_skips_invalid_and_duplicates(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """起動時の読み込みで、不正・保存先と id が違う・サービス ID が重なるものを読み飛ばすこと"""
    broken = flow_data("b-broken")
    broken["edges"] = []
    mismatch = flow_data("other")
    store = MemoryStore(
        [
            flow_data("a-ok", service_ids=["svc"]),
            broken,
            flow_data("d-dup", service_ids=["svc"]),
        ]
    )
    store.data["c-mismatch"] = mismatch
    service = _service(store)

    with caplog.at_level(logging.WARNING):
        service.load()

    assert [w["id"] for w in service.list_workflows()] == ["a-ok"]
    assert "b-broken" in caplog.text
    assert "c-mismatch" in caplog.text
    assert "d-dup" in caplog.text


@pytest.mark.parametrize(
    "body",
    [
        [],
        "text",
        {"nodes": 5},
        {"nodes": [{"id": [1], "config": {"properties": {"API_KEY": "********"}}}]},
        {"id": [1]},
    ],
)
def test_service_rejects_malformed_body_with_graph_error(body: Any) -> None:
    """形が壊れた本文は、更新・検証・作成のどれでも、内部エラーでなく定義の不正として弾くこと"""
    service = _service()
    service.create(flow_data("wf-1"))

    with pytest.raises(GraphError):
        service.update("wf-1", body)
    with pytest.raises(GraphError):
        service.validate(body)
    with pytest.raises(GraphError):
        service.create(body)


class _FailingUpdateStore(MemoryStore):
    """2 回目の書き込みで失敗する保存場所（DB の障害の代わり）。"""

    def update(
        self, graph_id: str, data: dict[str, Any], expected_revision: int
    ) -> int:
        """2 回目からは失敗する。

        Parameters
        ----------
        graph_id : str
            ワークフローの ID。
        data : dict[str, Any]
            定義。
        expected_revision : int
            更新時に一致を要求するrevision。

        Returns
        -------
        int
            保存後のrevision。

        Raises
        ------
        RuntimeError
            2 回目から。
        """
        raise RuntimeError("write failed")


def test_service_update_is_atomic_when_store_write_fails() -> None:
    """更新で保存に失敗しても、元の保存・登録・一覧が残ること"""
    store = _FailingUpdateStore()
    service = _service(store)
    service.create(flow_data("wf-1", service_ids=["svc"]))

    with pytest.raises(RuntimeError, match="write failed"):
        service.update("wf-1", flow_data("wf-1", service_ids=["new"]))

    assert service.get("wf-1")["serviceIds"] == ["svc"]
    assert isinstance(_resolved(service, "svc"), FlowWorkflow)
    assert isinstance(_resolved(service, "new"), FailingWorkflow)
    assert store.data["wf-1"]["serviceIds"] == ["svc"]


def test_mask_secrets_by_name_suffix_and_full_reference() -> None:
    """名前が API_KEY などで終わる値だけ伏せ（MAX_TOKENS は伏せない）、参照以外が混ざる値も伏せること"""
    data = flow_data(
        properties={
            **ECHO_WITH_SECRET,
            "API_KEY": "${PREFIX}sk-real${SUFFIX}",
            "MAX_TOKENS": "1024",
        }
    )

    draft = next(n for n in mask_secrets(data)["nodes"] if n["id"] == "draft")

    assert draft["config"]["properties"]["API_KEY"] == MASK
    assert draft["config"]["properties"]["MAX_TOKENS"] == "1024"


@pytest.mark.parametrize("version", [1, 2, 6])
def test_service_rejects_unsupported_version(version: int) -> None:
    """対応外の version（読み込みをやめた版 1・版 2 を含む）を弾くこと。"""
    data = flow_data("polish")
    data["version"] = version

    with pytest.raises(GraphError, match="version"):
        _service().create(data)


def test_service_masks_echo_api_key_and_keeps_it_on_masked_update() -> None:
    """Echo のダミーの API キーも取得で伏せ、伏せた値のまま更新しても保存済みの値が残ること"""
    store = MemoryStore()
    service = _service(store)
    created = service.create(flow_data("polish", properties=ECHO_WITH_SECRET))
    draft = next(n for n in service.get("polish")["nodes"] if n["id"] == "draft")
    assert created["nodes"][1]["config"]["properties"]["API_KEY"] == MASK
    assert draft["config"]["properties"]["API_KEY"] == MASK
    assert draft["config"]["properties"]["URL"] == "http://echo.invalid"

    masked = service.get("polish")
    masked["name"] = "改名"
    service.update("polish", masked)

    stored = store.data["polish"]
    assert stored["name"] == "改名"
    assert stored["nodes"][1]["config"]["properties"]["API_KEY"] == "real-secret"


def test_service_create_flow_rejects_masked_value() -> None:
    """取得の応答（伏せた値）をそのまま作成に送ると、保存せずに弾くこと"""
    store = MemoryStore()
    service = _service(store)
    service.create(flow_data("polish", properties=ECHO_WITH_SECRET))
    copied = service.get("polish")
    copied["id"] = "polish2"
    copied["serviceIds"] = ["polish2"]

    with pytest.raises(GraphError, match="伏せた値のまま"):
        service.create(copied)

    assert list(store.data) == ["polish"]


def test_service_keeps_retrieval_password_reference_unmasked() -> None:
    """検索ノードの VDB_PASSWORD を環境変数の参照で書けば、伏せずに返し、更新でもそのまま残ること"""
    store = MemoryStore()
    service = _service(store)
    created = service.create(rag_check_flow_data())
    ret = next(n for n in created["nodes"] if n["id"] == "ret")
    assert ret["config"]["properties"]["VDB_PASSWORD"].startswith("${")

    masked = service.get("rag-check")
    masked["name"] = "改名"
    service.update("rag-check", masked)

    stored_ret = next(n for n in store.data["rag-check"]["nodes"] if n["id"] == "ret")
    assert stored_ret["config"]["properties"]["VDB_PASSWORD"].startswith("${")


@pytest.mark.parametrize("version", [1, 2])
def test_service_deletes_unloadable_saved_workflow_and_allows_recreate(
    version: int,
) -> None:
    """保存先に残った版 3 以外の定義は、一覧に出ないが削除でき、同じ ID・サービス ID で版 3 を作り直せること"""
    old = flow_data("sample-echo")
    old["version"] = version
    service = _service(MemoryStore([old]))
    service.load()
    assert service.list_workflows() == []
    with pytest.raises(StudioConflictError):
        service.create(flow_data("sample-echo"))

    service.delete("sample-echo")
    service.create(flow_data("sample-echo"))

    assert [w["id"] for w in service.list_workflows()] == ["sample-echo"]
    assert isinstance(_resolved(service, "sample-echo"), FlowWorkflow)


@pytest.mark.parametrize("graph_id", ["none", "Not_Valid!"])
def test_service_delete_missing_or_invalid_id_is_not_found(graph_id: str) -> None:
    """保存先にない ID・形の不正な ID の削除は、見つからないエラーになること"""
    with pytest.raises(StudioNotFoundError):
        _service().delete(graph_id)


# ---- サービス ID → ワークフロー（当て方の細かい順は test_service_ids.py） ----


def test_service_resolve_uses_suffix_workflow_and_rejects_invalid_suffix() -> None:
    """末尾 * に当たると接尾辞を入れたワークフローを作って使い回し、不正な接尾辞は 400 にすること"""
    data = embedding_flow_data("kb-sync-template", "sync", service_ids=["kb-sync-*"])
    data["nodes"][1]["config"]["properties"]["VDB_TABLE_NAME"] = "docs_{name}"
    service = _service()
    service.create(data)

    first, resolution = service.resolve("kb-sync-hr", WorkflowKind.SYNC)
    second, _ = service.resolve("kb-sync-hr", WorkflowKind.SYNC)
    other, _ = service.resolve("kb-sync-ex", WorkflowKind.SYNC)

    assert isinstance(first, FlowWorkflow)
    assert first is second
    assert first is not other
    assert resolution.source == MatchSource.PREFIX
    assert resolution.pattern == "kb-sync-*"
    with pytest.raises(EmulatorError) as error:
        service.resolve("kb-sync-HR", WorkflowKind.SYNC)
    assert error.value.status == 400


def test_service_resolve_fails_on_kind_mismatch() -> None:
    """学習のワークフローをチャットとして呼ぶと、理由つきで失敗するワークフローになること"""
    service = _service()
    service.create(embedding_flow_data("kb-learn", "learn"))

    workflow, resolution = service.resolve("kb-learn", WorkflowKind.CHAT)

    assert isinstance(workflow, FailingWorkflow)
    assert resolution.error is not None
    assert "学習のワークフロー" in resolution.error


def test_service_forgets_suffix_workflows_on_delete() -> None:
    """ワークフローを消すと、接尾辞ごとに作ったワークフローも呼べなくなること"""
    data = embedding_flow_data("kb-sync-template", "sync", service_ids=["kb-sync-*"])
    data["nodes"][1]["config"]["properties"]["VDB_TABLE_NAME"] = "docs_{name}"
    service = _service()
    service.create(data)
    service.resolve("kb-sync-hr", WorkflowKind.SYNC)

    service.delete("kb-sync-template")

    assert isinstance(
        _resolved(service, "kb-sync-hr", WorkflowKind.SYNC), FailingWorkflow
    )


# ---- 試し実行 ----


async def test_service_run_chat_returns_answer_and_service_id() -> None:
    """チャットの試し実行で、回答と、呼んだことにしたサービス ID が返ること"""
    service = _service()
    service.create(chat_flow_data("chat", service_ids=["my-chat"]))

    result = await service.run("chat", RunInputs(question="こんにちは"))

    assert result["error"] is None
    assert "こんにちは" in result["output"]
    assert result["serviceId"] == "my-chat"


async def test_service_run_sync_uses_params_and_suffix() -> None:
    """同期の試し実行で、start・end と接尾辞を入れた保存先を使い、TSV を返すこと"""
    connection = _FakeConnection([("/fs/a.md", "1", "f-1")])
    data = embedding_flow_data("kb-sync-template", "sync", service_ids=["kb-sync-*"])
    data["nodes"][1]["config"]["properties"]["VDB_TABLE_NAME"] = "docs_{name}"
    service = _service(connection=connection)
    service.create(data)

    result = await service.run(
        "kb-sync-template", RunInputs(params={"start": "0", "end": "10"}, suffix="hr")
    )

    assert result["error"] is None
    assert result["output"] == '"/fs/a.md"\t"1"\t"f-1"\r\n'
    assert result["serviceId"] == "kb-sync-hr"
    assert "docs_hr" in connection.queries[0]


def _with_name(data: dict[str, Any]) -> dict[str, Any]:
    """埋め込みのワークフローの保存先テーブルを `docs_{name}`（接尾辞で分ける）にする。

    Parameters
    ----------
    data : dict[str, Any]
        `embedding_flow_data` の定義。

    Returns
    -------
    dict[str, Any]
        テーブル名を書き換えた定義。
    """
    data["nodes"][1]["config"]["properties"]["VDB_TABLE_NAME"] = "docs_{name}"
    return data


@pytest.mark.parametrize(
    ("data", "inputs", "message"),
    [
        (chat_flow_data("wf"), RunInputs(question=" "), "質問を入力"),
        (chat_flow_data("wf"), RunInputs(question="あ" * 4001), "4000 文字"),
        (embedding_flow_data("wf", "learn"), RunInputs(), "学習するファイル"),
        (embedding_flow_data("wf", "delete"), RunInputs(), "パート ID"),
        (embedding_flow_data("wf", "sync"), RunInputs(), "start・end"),
        (
            embedding_flow_data("wf", "sync", service_ids=["kb-sync-*"]),
            RunInputs(params={"start": "0"}),
            "接尾辞",
        ),
        (
            _with_name(embedding_flow_data("wf", "sync", service_ids=["kb-sync-*"])),
            RunInputs(params={"start": "0"}, suffix="Bad-Name"),
            "接尾辞が不正",
        ),
    ],
)
async def test_service_run_rejects_missing_or_invalid_input(
    data: dict[str, Any], inputs: RunInputs, message: str
) -> None:
    """ワークフローの種類に要る入力がない・不正なとき、400 にすること"""
    service = _service()
    service.create(data)

    with pytest.raises(StudioRunError, match=message) as error:
        await service.run("wf", inputs)

    assert error.value.status == 400


async def test_service_run_unknown_workflow_is_not_found() -> None:
    """ないワークフローの試し実行は、見つからないエラーになること"""
    with pytest.raises(StudioNotFoundError):
        await _service().run("none", RunInputs(question="x"))


def test_resolve_accepts_any_suffix_without_name() -> None:
    """{name} を使わない末尾 * のワークフローは、接尾辞を検証せずに動くこと（テーブル名に入らないため）"""
    service = StudioService(
        MemoryStore([chat_flow_data("assistant", service_ids=["assistant-*"])]),
        environ=os.environ,
    )
    service.load()

    _, resolution = service.resolve("assistant-gpt-4o", WorkflowKind.CHAT)

    assert resolution.error is None
    assert resolution.pattern == "assistant-*"
    assert service.explain("assistant-GPT.4o").error is None


async def test_run_uses_catch_all_without_suffix() -> None:
    """末尾 * と受け皿を持つワークフローは、接尾辞なしの試し実行を受け皿として動かすこと"""
    service = StudioService(
        MemoryStore([chat_flow_data("chat", service_ids=["chat-*", "*"])]),
        environ=os.environ,
    )
    service.load()

    result = await service.run("chat", RunInputs(question="こんにちは"))

    assert result["error"] is None
    assert result["serviceId"] == "*"
