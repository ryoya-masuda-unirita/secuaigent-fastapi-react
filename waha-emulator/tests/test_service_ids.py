"""サービス ID の当て方（完全一致・末尾 *・受け皿）と、どのワークフローで動くかの説明。"""

from typing import Any

import httpx
import pytest
from embedding_adapter.constants import PropertyIds as EmbeddingPropertyIds

from tests.conftest import API, running_emulator, start_session, upload
from tests.fake_store import MemoryStore
from tests.studio_support import (
    VDB_PASSWORD_ENV,
    catch_all_echo_flow,
    chat_flow_data,
    embedding_flow_data,
    flow_data,
)
from waha_emulator.errors import EmulatorError
from waha_emulator.servicerun.executions import ExecutionLog
from waha_emulator.servicerun.sessions import SLOT_FILE, SLOT_QUESTION, SlotFile
from waha_emulator.workflows.engine import FlowWorkflow
from waha_emulator.workflows.service import (
    MAX_SUFFIX_WORKFLOWS,
    FailingWorkflow,
    StudioService,
)
from waha_emulator.workflows.service_ids import (
    CATCH_ALL_WARNING,
    INVALID_SUFFIX_MESSAGE,
    UNREGISTERED_NOTE,
    MatchSource,
    Resolution,
    WorkflowKind,
    call_kind,
    check_service_ids,
    check_suffix,
    match_service_id,
)
from waha_emulator.workflows.validation import GraphError

ENVIRON = {VDB_PASSWORD_ENV: "password"}
SLOT = SlotFile("x.txt", "text/plain", b"x")


def _folder_flow(flow_id: str, operation: str, prefix: str) -> dict[str, Any]:
    """末尾 * のサービス ID で、保存先に接尾辞を入れる埋め込みのワークフローを作る。

    Parameters
    ----------
    flow_id : str
        ワークフローの ID。
    operation : str
        `learn`・`delete`・`sync`。
    prefix : str
        サービス ID の前の部分（例: `kb-learn-`）。

    Returns
    -------
    dict[str, Any]
        定義。
    """
    data = embedding_flow_data(flow_id, operation, service_ids=[f"{prefix}*"])
    data["nodes"][1]["config"]["properties"]["VDB_TABLE_NAME"] = "docs_{name}"
    return data


def _service(*workflows: dict[str, Any]) -> StudioService:
    """メモリ上の保存場所にワークフローを入れ、読み込んだ管理を作る。

    Parameters
    ----------
    *workflows : dict[str, Any]
        入れておくワークフロー。

    Returns
    -------
    StudioService
        ワークフローの管理。
    """
    service = StudioService(MemoryStore(list(workflows)), environ=ENVIRON)
    service.load()
    return service


def _table_name(workflow: Any) -> str:
    """埋め込みのワークフローの保存先（VDB_TABLE_NAME）を取り出す。

    Parameters
    ----------
    workflow : Any
        ワークフロー（FlowWorkflow）。

    Returns
    -------
    str
        テーブル名。
    """
    assert isinstance(workflow, FlowWorkflow)
    return str(workflow._plans["embed"].properties[EmbeddingPropertyIds.VDB_TABLE_NAME])


# ---- 呼び出しの種類 ----


@pytest.mark.parametrize(
    ("params", "inputs", "expected"),
    [
        ({"start": "0", "end": "100"}, {}, WorkflowKind.SYNC),
        ({"splitLength": "500", "filepath": ""}, {SLOT_FILE: SLOT}, WorkflowKind.LEARN),
        ({"filepath": "/mnt/a.txt"}, {}, WorkflowKind.LEARN),
        ({}, {SLOT_FILE: SLOT}, WorkflowKind.DELETE),
        ({}, {SLOT_QUESTION: SLOT}, WorkflowKind.CHAT),
        ({}, {SLOT_QUESTION: SLOT, SLOT_FILE: SLOT}, WorkflowKind.CHAT),
        ({"streamfilepath": "/tmp/s"}, {}, WorkflowKind.CHAT),
    ],
)
def test_call_kind_is_decided_from_params_and_slots(
    params: dict[str, str], inputs: dict[str, SlotFile], expected: WorkflowKind
) -> None:
    """パラメータとスロットから、同期・学習・削除・チャットを見分けること"""
    assert call_kind(params, inputs) == expected


# ---- 当て方 ----


def test_match_prefers_exact_then_longest_prefix_then_catch_all() -> None:
    """完全一致 → 前の部分が長い末尾 * → 受け皿の順に当てること"""
    registered = {
        "kb-learn-hr": "exact",
        "kb-*": "short",
        "kb-learn-*": "long",
        "*": "default",
    }

    exact = match_service_id("kb-learn-hr", registered, WorkflowKind.CHAT)
    longest = match_service_id("kb-learn-sales", registered, WorkflowKind.CHAT)
    short = match_service_id("kb-sync-hr", registered, WorkflowKind.CHAT)
    catch_all = match_service_id("other", registered, WorkflowKind.CHAT)

    assert exact is not None and exact.workflow_id == "exact"
    assert exact.source == MatchSource.EXACT and exact.suffix is None
    assert longest is not None and longest.workflow_id == "long"
    assert longest.source == MatchSource.PREFIX
    assert (longest.pattern, longest.suffix) == ("kb-learn-*", "sales")
    assert short is not None and (short.workflow_id, short.suffix) == (
        "short",
        "sync-hr",
    )
    assert catch_all is not None and catch_all.source == MatchSource.CATCH_ALL


def test_catch_all_matches_only_chat() -> None:
    """受け皿（*）は、チャットのときだけ当てること（学習・削除・同期は登録なし）"""
    registered = {"*": "default"}

    for kind in (WorkflowKind.LEARN, WorkflowKind.DELETE, WorkflowKind.SYNC):
        assert match_service_id("svc", registered, kind) is None
    assert match_service_id("svc", registered, WorkflowKind.CHAT) is not None


def test_prefix_needs_non_empty_suffix() -> None:
    """前の部分そのもの（接尾辞が空）や、前の部分が違うものは、末尾 * に当てないこと"""
    registered = {"kb-learn-*": "folders"}

    assert match_service_id("kb-learn-", registered, WorkflowKind.LEARN) is None
    assert match_service_id("kb-learn", registered, WorkflowKind.LEARN) is None
    assert match_service_id("x-kb-learn-hr", registered, WorkflowKind.LEARN) is None


def test_literal_wildcard_service_id_is_not_an_exact_match() -> None:
    """`kb-learn-*` そのもので呼ばれても完全一致にせず、接尾辞 `*` として扱うこと"""
    found = match_service_id("kb-learn-*", {"kb-learn-*": "f"}, WorkflowKind.LEARN)

    assert found is not None and found.suffix == "*"
    with pytest.raises(GraphError):
        check_suffix(found.suffix)


# ---- 書き方の検証 ----


@pytest.mark.parametrize(
    ("service_ids", "kind", "uses_placeholder", "message"),
    [
        (("kb-*-x",), WorkflowKind.CHAT, False, "末尾に 1 つだけ"),
        (("**",), WorkflowKind.CHAT, False, "末尾に 1 つだけ"),
        ((" svc",), WorkflowKind.CHAT, False, "空白"),
        (("*",), WorkflowKind.LEARN, False, "受け皿"),
        (("kb-learn",), WorkflowKind.LEARN, True, "すべて末尾 *"),
        (("kb-learn-*", "kb-learn"), WorkflowKind.LEARN, True, "すべて末尾 *"),
        (("*",), WorkflowKind.CHAT, True, "すべて末尾 *"),
    ],
)
def test_check_service_ids_rejects_invalid_forms(
    service_ids: tuple[str, ...],
    kind: WorkflowKind,
    uses_placeholder: bool,
    message: str,
) -> None:
    """* の位置・受け皿の種類・{name} と末尾 * の組み合わせが違えば、400 の理由にすること"""
    with pytest.raises(GraphError, match=message):
        check_service_ids(service_ids, kind, uses_placeholder)


def test_check_service_ids_accepts_valid_forms() -> None:
    """完全一致・末尾 *・チャットの受け皿・{name} と末尾 * の組み合わせを受け付けること"""
    check_service_ids(("svc", "kb-*", "*"), WorkflowKind.CHAT, False)
    check_service_ids(("kb-learn-*", "learn-*"), WorkflowKind.LEARN, True)


@pytest.mark.parametrize("suffix", ["a", "hr_dept", "x" * 40, "a1_b2"])
def test_check_suffix_accepts_lowercase_digits_and_underscore(suffix: str) -> None:
    """英小文字・数字・_ の 1〜40 文字は受け付けること"""
    check_suffix(suffix)


@pytest.mark.parametrize("suffix", ["", "hr-dept", "HR", "a.b", "x" * 41, "a b"])
def test_check_suffix_rejects_unsafe_suffix(suffix: str) -> None:
    """ハイフン・大文字・ドット・長すぎる接尾辞は拒否すること（保存先のテーブル名になるため）"""
    with pytest.raises(GraphError, match="接尾辞が不正"):
        check_suffix(suffix)


def test_saving_placeholder_workflow_with_exact_service_id_is_rejected() -> None:
    """{name} を使うのに完全一致のサービス ID があるワークフローは、保存できないこと"""
    data = _folder_flow("folders", "learn", "kb-learn-")
    data["serviceIds"] = ["kb-learn"]
    service = _service()

    with pytest.raises(GraphError, match="すべて末尾 \\*"):
        service.create(data)


# ---- StudioService.resolve ----


def test_resolve_unregistered_returns_failing_workflow() -> None:
    """登録がなければ、いつも失敗するワークフローと、登録なしの説明を返すこと"""
    service = _service(chat_flow_data("my-chat"))

    workflow, resolution = service.resolve("typo", WorkflowKind.CHAT)

    assert isinstance(workflow, FailingWorkflow)
    assert workflow.message == "サービス ID「typo」のワークフローが登録されていません"
    assert resolution.source == MatchSource.UNREGISTERED
    assert resolution.error == workflow.message


def test_resolve_kind_mismatch_fails() -> None:
    """ワークフローと呼び出しの種類が違えば、失敗するワークフローと理由を返すこと"""
    service = _service(embedding_flow_data("kb-learn", "learn"))

    workflow, resolution = service.resolve("kb-learn", WorkflowKind.DELETE)

    assert isinstance(workflow, FailingWorkflow)
    assert resolution.source == MatchSource.EXACT
    assert resolution.error is not None
    assert "学習のワークフロー「kb-learn」ですが、削除として呼ばれました" in (
        resolution.error
    )
    assert resolution.info is not None and resolution.info.kind == WorkflowKind.LEARN


def test_resolve_exact_and_catch_all() -> None:
    """完全一致はそのワークフロー、登録のないチャットは受け皿で動くこと"""
    service = _service(chat_flow_data("my-chat"), catch_all_echo_flow())

    exact, exact_resolution = service.resolve("my-chat", WorkflowKind.CHAT)
    fallback, fallback_resolution = service.resolve("other", WorkflowKind.CHAT)

    assert isinstance(exact, FlowWorkflow) and exact.flow.id == "my-chat"
    assert exact_resolution.error is None
    assert isinstance(fallback, FlowWorkflow) and fallback.flow.id == "default"
    assert fallback_resolution.source == MatchSource.CATCH_ALL
    assert fallback_resolution.notes() == [CATCH_ALL_WARNING]


def test_resolve_prefix_substitutes_suffix_into_table_name() -> None:
    """末尾 * で呼ばれると、接尾辞を {name} に入れた保存先のワークフローになること"""
    service = _service(
        _folder_flow("learn-folders", "learn", "kb-learn-"),
        _folder_flow("delete-folders", "delete", "kb-delete-"),
    )

    hr, resolution = service.resolve("kb-learn-hr", WorkflowKind.LEARN)
    sales, _ = service.resolve("kb-learn-sales", WorkflowKind.LEARN)
    hr_delete, _ = service.resolve("kb-delete-hr", WorkflowKind.DELETE)

    assert resolution.source == MatchSource.PREFIX
    assert resolution.pattern == "kb-learn-*"
    assert _table_name(hr) == "docs_hr"
    assert _table_name(sales) == "docs_sales"
    # 学習と削除で同じ接尾辞を付けると、同じ保存先を指す
    assert _table_name(hr_delete) == "docs_hr"


def test_resolve_prefix_reuses_workflow_per_suffix() -> None:
    """同じ接尾辞なら作ったワークフローを使い回し、違えば別に作ること"""
    service = _service(_folder_flow("learn-folders", "learn", "kb-learn-"))

    first, _ = service.resolve("kb-learn-hr", WorkflowKind.LEARN)
    again, _ = service.resolve("kb-learn-hr", WorkflowKind.LEARN)
    other, _ = service.resolve("kb-learn-sales", WorkflowKind.LEARN)

    assert first is again
    assert first is not other


def test_resolve_prefix_without_placeholder_uses_saved_workflow() -> None:
    """{name} を使わない末尾 * のワークフローは、接尾辞ごとに作らず同じものを使うこと"""
    service = _service(chat_flow_data("polish", service_ids=["polish-*"]))

    first, _ = service.resolve("polish-a", WorkflowKind.CHAT)
    second, _ = service.resolve("polish-b", WorkflowKind.CHAT)

    assert first is second


def test_resolve_suffix_workflows_are_bounded() -> None:
    """接尾辞を変えながら呼ばれても、覚えておくワークフローが上限を超えて増えないこと"""
    service = _service(_folder_flow("learn-folders", "learn", "kb-learn-"))

    for i in range(MAX_SUFFIX_WORKFLOWS + 5):
        service.resolve(f"kb-learn-f{i}", WorkflowKind.LEARN)

    assert len(service._suffix_workflows) == MAX_SUFFIX_WORKFLOWS


@pytest.mark.parametrize(
    "service_id", ["kb-learn-hr-dept", "kb-learn-HR", "kb-learn-a.b"]
)
def test_resolve_invalid_suffix_raises_400(service_id: str) -> None:
    """接尾辞が不正なら 400 にし、ワークフローを作らないこと"""
    service = _service(_folder_flow("learn-folders", "learn", "kb-learn-"))

    with pytest.raises(EmulatorError) as exc_info:
        service.resolve(service_id, WorkflowKind.LEARN)

    assert exc_info.value.status == 400
    assert exc_info.value.message == INVALID_SUFFIX_MESSAGE
    assert service._suffix_workflows == {}


def test_delete_removes_service_ids_and_suffix_workflows() -> None:
    """ワークフローを消すと、そのサービス ID は登録なしになり、作ったものも捨てること"""
    service = _service(_folder_flow("learn-folders", "learn", "kb-learn-"))
    service.resolve("kb-learn-hr", WorkflowKind.LEARN)

    service.delete("learn-folders")

    workflow, resolution = service.resolve("kb-learn-hr", WorkflowKind.LEARN)
    assert isinstance(workflow, FailingWorkflow)
    assert resolution.source == MatchSource.UNREGISTERED
    assert service._suffix_workflows == {}


# ---- explain・一覧 ----


def test_explain_reports_models_without_secrets() -> None:
    """ノードごとの VENDOR（ID は名前に直す）・モデル名を出し、API キーは出さないこと"""
    data = flow_data(
        "rag",
        retrieval=True,
        properties={
            "VENDOR": "1",
            "URL": "https://example.openai.azure.com",
            "API_KEY": "${AZURE_KEY}",
            "MODEL_NAME": "gpt-4o",
        },
    )
    service = StudioService(
        MemoryStore([data]), environ={**ENVIRON, "AZURE_KEY": "secret-value"}
    )
    service.load()

    resolution = service.explain("rag").to_json()

    assert resolution["source"] == "exact"
    assert resolution["kind"] == "chat"
    assert resolution["workflowId"] == "rag"
    assert {
        "node": "下書き",
        "role": "生成AI",
        "vendor": "AzureOpenAI",
        "model": "gpt-4o",
    } in (resolution["models"])
    assert any(m["role"] == "検索（質問の埋め込み）" for m in resolution["models"])
    assert "secret-value" not in str(resolution)


def test_explain_unregistered_and_invalid_suffix() -> None:
    """登録なしは注意と理由、末尾 * で接尾辞が不正なら理由を返すこと（ワークフローは作らない）"""
    service = _service(_folder_flow("learn-folders", "learn", "kb-learn-"))

    unregistered = service.explain("nothing")
    invalid = service.explain("kb-learn-HR")
    valid = service.explain("kb-learn-hr")

    assert unregistered.source == MatchSource.UNREGISTERED
    assert unregistered.notes() == [UNREGISTERED_NOTE]
    assert invalid.source == MatchSource.PREFIX
    assert invalid.error == INVALID_SUFFIX_MESSAGE
    assert valid.error is None
    assert valid.info is not None and valid.info.kind == WorkflowKind.LEARN
    assert service._suffix_workflows == {}


def test_service_id_entries_groups_by_form() -> None:
    """一覧は、完全一致・末尾 *・受け皿に分け、サービス ID の順に並べること"""
    service = _service(
        chat_flow_data("b-chat", service_ids=["b-chat", "a-chat"]),
        _folder_flow("learn-folders", "learn", "kb-learn-"),
        catch_all_echo_flow(),
    )

    entries = service.service_id_entries()

    assert [e["serviceId"] for e in entries["services"]] == ["a-chat", "b-chat"]
    assert [e["source"] for e in entries["services"]] == ["exact", "exact"]
    assert [(e["serviceId"], e["kind"]) for e in entries["templates"]] == [
        ("kb-learn-*", "learn")
    ]
    assert [(e["serviceId"], e["source"]) for e in entries["catchAll"]] == [
        ("*", "catch-all")
    ]


def test_execution_log_keeps_newest_first_within_limit() -> None:
    """最近の呼び出しは新しい順で、上限を超えると古いものから消えること"""
    log = ExecutionLog(size=2)
    for service_id in ("a", "b", "c"):
        log.record(Resolution(service_id, MatchSource.UNREGISTERED), WorkflowKind.CHAT)

    assert [e["serviceId"] for e in log.recent()] == ["c", "b"]


# ---- 管理用 API ----


async def test_admin_resolve_and_list_service_ids() -> None:
    """管理用 API で、サービス ID の解決結果と、書き方ごとの一覧を返すこと"""
    workflows = [
        chat_flow_data("my-chat"),
        _folder_flow("learn-folders", "learn", "kb-learn-"),
        catch_all_echo_flow(),
    ]
    async with running_emulator(workflows=workflows) as (_, client):
        exact = await client.get(
            "/admin/service-ids/resolve", params={"serviceId": " my-chat "}
        )
        prefix = await client.get(
            "/admin/service-ids/resolve", params={"serviceId": "kb-learn-hr"}
        )
        catch_all = await client.get(
            "/admin/service-ids/resolve", params={"serviceId": "typo"}
        )
        listing = await client.get("/admin/service-ids")

    assert exact.json()["source"] == "exact"
    assert exact.json()["workflowId"] == "my-chat"
    assert prefix.json()["source"] == "prefix"
    assert prefix.json()["pattern"] == "kb-learn-*"
    assert prefix.json()["kind"] == "learn"
    assert catch_all.json()["source"] == "catch-all"
    assert catch_all.json()["notes"] == [CATCH_ALL_WARNING]
    body = listing.json()
    assert [e["serviceId"] for e in body["services"]] == ["my-chat"]
    assert [e["serviceId"] for e in body["templates"]] == ["kb-learn-*"]
    assert [e["serviceId"] for e in body["catchAll"]] == ["*"]


async def test_admin_resolve_unregistered_without_catch_all() -> None:
    """受け皿がなければ、登録のないサービス ID は unregistered と理由を返すこと"""
    async with running_emulator(workflows=[]) as (_, client):
        response = await client.get(
            "/admin/service-ids/resolve", params={"serviceId": "typo"}
        )

    body = response.json()
    assert body["source"] == "unregistered"
    assert body["workflowId"] is None
    assert body["error"] == "サービス ID「typo」のワークフローが登録されていません"
    assert body["notes"] == [UNREGISTERED_NOTE]


@pytest.mark.parametrize("value", ["", "   "])
async def test_admin_resolve_requires_service_id(value: str) -> None:
    """サービス ID が空（空白だけ）なら 400 になること"""
    async with running_emulator() as (_, client):
        response = await client.get(
            "/admin/service-ids/resolve", params={"serviceId": value}
        )

    assert response.status_code == 400


async def _execute(
    client: httpx.AsyncClient,
    service_id: str,
    slot: str,
    params: dict[str, str] | None = None,
) -> str:
    """セッションを開き、スロットを 1 つ置いて execute する。

    Parameters
    ----------
    client : httpx.AsyncClient
        エミュレーターにつないだクライアント。
    service_id : str
        サービス ID。
    slot : str
        置くスロット。
    params : dict[str, str] | None
        execute のパラメータ。

    Returns
    -------
    str
        execute の応答（完了まで待つ）。
    """
    session_id = await start_session(client)
    await upload(client, session_id, slot, b"x")
    response = await client.get(
        f"{API}/execute/{service_id}",
        params={"sessionid": session_id, **(params or {})},
    )
    return response.text


async def test_admin_executions_record_kind_and_source() -> None:
    """最近の呼び出しに、呼び出しの種類・当て方・理由が新しい順で残ること"""
    workflows = [chat_flow_data("my-chat"), catch_all_echo_flow()]
    async with running_emulator(workflows=workflows) as (_, client):
        await _execute(client, "my-chat", "question")
        await _execute(client, "typo", "question")
        await _execute(client, "kb-learn", "file", {"splitLength": "500"})
        await _execute(client, "kb-delete", "file")
        await _execute(client, "kb-sync", "file", {"start": "0", "end": "100"})
        response = await client.get("/admin/executions")

    executions = response.json()["executions"]
    assert [(e["serviceId"], e["kind"], e["source"]) for e in executions] == [
        ("kb-sync", "sync", "unregistered"),
        ("kb-delete", "delete", "unregistered"),
        ("kb-learn", "learn", "unregistered"),
        ("typo", "chat", "catch-all"),
        ("my-chat", "chat", "exact"),
    ]
    assert executions[-1]["workflowId"] == "my-chat"
    assert executions[0]["error"] == (
        "サービス ID「kb-sync」のワークフローが登録されていません"
    )


async def test_execute_invalid_suffix_returns_400() -> None:
    """末尾 * に当たったが接尾辞が不正な execute は、400 で拒否されること"""
    workflows = [_folder_flow("learn-folders", "learn", "kb-learn-")]
    async with running_emulator(workflows=workflows) as (_, client):
        session_id = await start_session(client)
        await upload(client, session_id, "file", b"x")
        response = await client.get(
            f"{API}/execute/kb-learn-hr-dept",
            params={"sessionid": session_id, "splitLength": "500"},
        )

    assert response.status_code == 400
    assert INVALID_SUFFIX_MESSAGE in response.text
