"""サービス ID の解決結果（どの定義・どのモデルで動くか）と、最近の呼び出しのテスト（#635・#642）。"""

import json
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.conftest import (
    API,
    make_settings,
    running_emulator,
    start_session,
    upload,
    wait_for_result,
)
from tests.studio_support import RETRIEVAL_PROPERTIES, flow_data, graph_data
from waha_emulator.workflow_config import ECHO_PROPERTIES, parse_definition
from waha_emulator.workflows.registry import WorkflowRegistry
from waha_emulator.workflows.resolution import (
    DEFAULT_WARNING,
    SHADOW_NOTE,
    ExecutionKind,
    ExecutionLog,
    Resolution,
    ResolutionSource,
    WorkflowInfo,
    summarize_definition,
)

RESOLVE = "/admin/service-ids/resolve"
SERVICE_IDS = "/admin/service-ids"
EXECUTIONS = "/admin/executions"
ADMIN = "/admin/workflows"
SECRET = "super-secret-value"
QUESTION = "こんにちは"


class _Dummy:
    """登録だけに使うワークフロー（動かさない）。"""

    async def run(self, request: Any) -> str:
        """呼ばれない。

        Parameters
        ----------
        request : Any
            入力。

        Returns
        -------
        str
            空。
        """
        return ""


def _workflows_file(tmp_path: Path) -> Path:
    """既定・サービス・ひな形を書いた設定ファイルを作る。

    Parameters
    ----------
    tmp_path : Path
        置き場所。

    Returns
    -------
    Path
        設定ファイル。
    """
    path = tmp_path / "workflows.json"
    path.write_text(
        json.dumps(
            {
                "default": {
                    "properties": {**ECHO_PROPERTIES, "MODEL_NAME": "default-model"}
                },
                "services": {
                    "file-chat": {
                        "properties": {
                            **ECHO_PROPERTIES,
                            "API_KEY": SECRET,
                            "MODEL_NAME": "file-model",
                        }
                    },
                    "shared": {"properties": dict(ECHO_PROPERTIES)},
                    "chat-*": {
                        "properties": {**ECHO_PROPERTIES, "MODEL_NAME": "m-{name}"}
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.fixture
async def emulator(tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    """設定ファイルと、エディターの保存先（JSON）を指定して起動したエミュレーター。

    Parameters
    ----------
    tmp_path : Path
        設定ファイルと保存先の置き場所。

    Yields
    ------
    httpx.AsyncClient
        クライアント。
    """
    studio_dir = tmp_path / "studio"
    settings = make_settings(
        WAHA_WORKFLOWS_FILE=str(_workflows_file(tmp_path)),
        WAHA_STUDIO_DIR=str(studio_dir),
    )
    async with running_emulator(settings) as (_, client):
        yield client


def test_summarize_generative_ai_definition_names_vendor_id() -> None:
    """生成AI の定義から VENDOR（ID は名前に直す）とモデル名を取り出し、API キーは取り出さないこと"""
    definition = parse_definition(
        {"properties": {**ECHO_PROPERTIES, "VENDOR": "99", "API_KEY": SECRET}},
        {},
        "test",
    )

    models = summarize_definition(definition)

    assert [m.to_json() for m in models] == [
        {"node": "生成AI", "role": "生成AI", "vendor": "Echo", "model": "echo"}
    ]
    assert SECRET not in repr(models)


def test_summarize_retrieval_definition_uses_node_name() -> None:
    """検索だけの定義（エディターの検索ノード）は、質問の埋め込みのモデルだけをノード名で出すこと"""
    definition = parse_definition(
        {
            "outputType": 1,
            "properties": {},
            "retrieval": {"properties": dict(RETRIEVAL_PROPERTIES)},
        },
        {},
        "test",
    )

    models = summarize_definition(definition, "社内検索")

    assert [(m.node, m.role, m.vendor, m.model) for m in models] == [
        ("社内検索", "検索（質問の埋め込み）", "Echo", "echo")
    ]


def test_registry_explain_prefers_editor_and_marks_shadowed_config() -> None:
    """エディターの保存が設定ファイルより優先され、隠していることが分かること。外すと設定ファイルに戻ること"""
    registry = WorkflowRegistry(
        _Dummy(),
        {"svc": _Dummy()},
        default_info=WorkflowInfo("既定の場所"),
        info_by_service_id={"svc": WorkflowInfo("設定ファイルの場所")},
    )
    registry.set_dynamic("svc", _Dummy(), WorkflowInfo("エディター", (), "wf", "WF"))

    saved = registry.explain("svc")
    registry.remove_dynamic("svc")
    restored = registry.explain("svc")

    assert saved.source == ResolutionSource.EDITOR
    assert saved.shadows_config is True
    assert SHADOW_NOTE in saved.notes()
    assert saved.to_json()["workflowName"] == "WF"
    assert restored.source == ResolutionSource.CONFIG
    assert restored.to_json()["origin"] == "設定ファイルの場所"


def test_registry_explain_default_has_warning() -> None:
    """登録のないサービス ID は既定で動き、注意が出ること"""
    registry = WorkflowRegistry(_Dummy(), default_info=WorkflowInfo("既定の場所"))

    resolution = registry.explain("typo")

    assert resolution.source == ResolutionSource.DEFAULT
    assert resolution.notes() == [DEFAULT_WARNING]
    assert resolution.to_json()["origin"] == "既定の場所"


def test_registry_explain_template_and_invalid_suffix() -> None:
    """ひな形に当てはまれば接尾辞を入れた説明、接尾辞が不正なら理由を返すこと（ワークフローは作らない）"""
    built: list[str] = []

    def factory(name: str) -> _Dummy:
        """作られた接尾辞を記録する。"""
        built.append(name)
        return _Dummy()

    registry = WorkflowRegistry(_Dummy())
    registry.register_template(
        "kb-", factory, lambda name: WorkflowInfo(f"ひな形 {name}")
    )

    ok = registry.explain("kb-hr")
    bad = registry.explain("kb-HR")

    assert ok.source == ResolutionSource.CONFIG_TEMPLATE
    assert ok.template_prefix == "kb-"
    assert ok.to_json()["origin"] == "ひな形 hr"
    assert bad.error is not None
    assert built == []


def test_registry_resolve_with_resolution_matches_resolve() -> None:
    """resolve_with_resolution は resolve と同じワークフローを選び、学習の未登録は unsupported になること"""
    default = _Dummy()
    registry = WorkflowRegistry(default)

    workflow, chat = registry.resolve_with_resolution("x", {})
    _, learning = registry.resolve_with_resolution("x", {"filepath": "/a"})

    assert workflow is default
    assert chat.source == ResolutionSource.DEFAULT
    assert learning.source == ResolutionSource.UNSUPPORTED


def test_execution_log_keeps_newest_first_within_size() -> None:
    """最近の呼び出しは新しい順で、上限を超えると古いものから消えること"""
    log = ExecutionLog(size=2)
    for service_id in ("a", "b", "c"):
        log.record(Resolution(service_id, ResolutionSource.DEFAULT), ExecutionKind.CHAT)

    assert [e["serviceId"] for e in log.recent()] == ["c", "b"]


async def test_resolve_api_shows_config_file_definition(
    emulator: httpx.AsyncClient,
) -> None:
    """設定ファイルのサービス ID は、ファイルの場所とモデルが返り、API キーは返らないこと"""
    response = await emulator.get(RESOLVE, params={"serviceId": "file-chat"})

    body = response.json()
    assert response.status_code == 200
    assert body["source"] == "config"
    assert "workflows.json の services" in body["origin"]
    assert body["models"] == [
        {"node": "生成AI", "role": "生成AI", "vendor": "Echo", "model": "file-model"}
    ]
    assert SECRET not in response.text


async def test_resolve_api_shows_editor_workflow(
    emulator: httpx.AsyncClient,
) -> None:
    """エディターで保存したサービス ID は、ワークフローの名前とノードごとのモデルが返ること"""
    await emulator.post(ADMIN, json=flow_data("polish", service_ids=["shared"]))

    body = (await emulator.get(RESOLVE, params={"serviceId": "shared"})).json()

    assert body["source"] == "editor"
    assert body["workflowId"] == "polish"
    assert body["workflowName"] == "推敲 polish"
    assert body["origin"].startswith("エディター（JSON ")
    assert body["shadowsConfig"] is True
    assert [m["node"] for m in body["models"]] == ["下書き", "推敲"]


async def test_resolve_api_shows_version1_editor_workflow(
    emulator: httpx.AsyncClient,
) -> None:
    """版 1 で保存したワークフローも、モデルが返ること"""
    await emulator.post(ADMIN, json=graph_data("v1", service_ids=["v1-svc"]))

    body = (await emulator.get(RESOLVE, params={"serviceId": "v1-svc"})).json()

    assert body["source"] == "editor"
    assert [m["role"] for m in body["models"]] == ["生成AI"]


async def test_resolve_api_shows_template_and_default(
    emulator: httpx.AsyncClient,
) -> None:
    """ひな形は接尾辞を入れたモデル、登録のないサービス ID は既定と注意が返ること"""
    template = (await emulator.get(RESOLVE, params={"serviceId": "chat-hr"})).json()
    default = (await emulator.get(RESOLVE, params={"serviceId": "typo"})).json()

    assert template["source"] == "config-template"
    assert template["templatePrefix"] == "chat-"
    assert template["models"][0]["model"] == "m-hr"
    assert default["source"] == "default"
    assert "workflows.json の default" in default["origin"]
    assert default["models"][0]["model"] == "default-model"
    assert default["notes"] == [DEFAULT_WARNING]


async def test_resolve_api_requires_service_id(emulator: httpx.AsyncClient) -> None:
    """サービス ID が空（空白だけ）なら 400 になること"""
    response = await emulator.get(RESOLVE, params={"serviceId": "  "})

    assert response.status_code == 400


async def test_resolve_api_without_config_file_names_llm_provider() -> None:
    """設定ファイルがなければ、既定の場所に LLM_PROVIDER が出ること（保存先がなくても使えること）"""
    async with running_emulator() as (_, client):
        body = (await client.get(RESOLVE, params={"serviceId": "x"})).json()

    assert body["origin"] == "LLM_PROVIDER=echo（設定ファイルなし）"


async def test_list_service_ids(emulator: httpx.AsyncClient) -> None:
    """一覧に、保存・設定ファイルのサービス ID、ひな形、既定が出ること"""
    await emulator.post(ADMIN, json=flow_data("polish", service_ids=["saved"]))

    body = (await emulator.get(SERVICE_IDS)).json()

    assert [(s["serviceId"], s["source"]) for s in body["services"]] == [
        ("file-chat", "config"),
        ("saved", "editor"),
        ("shared", "config"),
    ]
    assert [t["prefix"] for t in body["templates"]] == ["chat-"]
    assert body["default"]["source"] == "default"
    assert SECRET not in json.dumps(body)


async def _execute(client: httpx.AsyncClient, service_id: str) -> None:
    """質問を送って execute し、終わるまで待つ。

    Parameters
    ----------
    client : httpx.AsyncClient
        エミュレーターのクライアント。
    service_id : str
        サービス ID。
    """
    session_id = await start_session(client)
    await upload(client, session_id, "question", QUESTION.encode())
    await client.get(f"{API}/execute/{service_id}", params={"sessionid": session_id})
    assert await wait_for_result(client, session_id) == "SUCCESS"


async def test_execute_records_executions_and_warns_on_default(
    emulator: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    """execute が最近の呼び出しに残り、既定で動いたときだけ警告ログが出ること"""
    with caplog.at_level(logging.WARNING, logger="waha_emulator.routers.servicerun"):
        await _execute(emulator, "file-chat")
        registered_warnings = [
            r for r in caplog.records if "not registered" in r.message
        ]
        await _execute(emulator, "typo")

    executions = (await emulator.get(EXECUTIONS)).json()["executions"]
    default_warnings = [r for r in caplog.records if "not registered" in r.message]
    assert registered_warnings == []
    assert len(default_warnings) == 1
    assert "serviceId=typo" in default_warnings[0].getMessage()
    assert [(e["serviceId"], e["source"], e["kind"]) for e in executions] == [
        ("typo", "default", "chat"),
        ("file-chat", "config", "chat"),
    ]
