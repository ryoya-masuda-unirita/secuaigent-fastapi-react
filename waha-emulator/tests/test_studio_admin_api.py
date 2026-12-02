import base64
import copy
import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
from generative_ai_adapter.vendor import RUNNABLE_PROVIDERS

from tests.conftest import (
    ADMIN_AUTH_HEADERS,
    API,
    ScriptedProvider,
    make_settings,
    running_emulator,
    start_session,
    upload,
)
from tests.fake_store import MemoryStore
from tests.retrieval_fakes import FakeSearchClient
from tests.retrieval_fakes import runtime_factory as retrieval_runtime_factory
from tests.studio_support import (
    VDB_PASSWORD_ENV,
    embedding_flow_data,
    flow_data,
    rag_check_flow_data,
)
from tests.test_studio_engine import SequenceProvider
from waha_emulator.main import create_app
from waha_emulator.workflows.catalog import env_var_names

ADMIN = "/admin/workflows"


@pytest.fixture
async def admin() -> AsyncIterator[httpx.AsyncClient]:
    """空の保存場所（メモリ上の偽物）で起動したエミュレーターにつないだクライアント。

    Yields
    ------
    httpx.AsyncClient
        クライアント。
    """
    async with running_emulator(workflows=[]) as (_, client):
        yield client


async def test_create_then_get_and_list(admin: httpx.AsyncClient) -> None:
    """作成すると 201 で定義が返り、取得・一覧で読めること"""
    created = await admin.post(ADMIN, json=flow_data("wf-1"))
    fetched = await admin.get(f"{ADMIN}/wf-1")
    listed = await admin.get(ADMIN)

    assert created.status_code == 201
    assert fetched.status_code == 200
    assert fetched.json()["id"] == "wf-1"
    assert listed.json() == [
        {"id": "wf-1", "name": "推敲 wf-1", "serviceIds": ["wf-1"], "kind": "chat"}
    ]


async def test_create_invalid_definition_returns_400_with_reason(
    admin: httpx.AsyncClient,
) -> None:
    """不正な定義は 400 になり、理由が detail に入ること"""
    data = flow_data("wf-1")
    data["edges"] = []

    response = await admin.post(ADMIN, json=data)

    assert response.status_code == 400
    assert "つなぎ方が不正" in response.json()["detail"]


async def test_create_duplicate_returns_409(admin: httpx.AsyncClient) -> None:
    """id の重複とサービス ID の重複は 409 になること"""
    await admin.post(ADMIN, json=flow_data("wf-1", service_ids=["svc"]))

    same_id = await admin.post(ADMIN, json=flow_data("wf-1", service_ids=["x"]))
    same_service = await admin.post(ADMIN, json=flow_data("wf-2", service_ids=["svc"]))
    current = await admin.get(f"{ADMIN}/wf-1")

    assert same_id.status_code == 409
    assert same_service.status_code == 409
    assert current.json()["serviceIds"] == ["svc"]
    assert current.json()["revision"] == 1


async def test_validate_endpoint_does_not_save(admin: httpx.AsyncClient) -> None:
    """検証は ok を返すだけで保存せず、不正は 400 になること（{id} のパスと衝突しないこと）"""
    ok = await admin.post(f"{ADMIN}/validate", json=flow_data("wf-1"))
    broken = copy.deepcopy(flow_data("wf-1"))
    broken["nodes"] = []
    bad = await admin.post(f"{ADMIN}/validate", json=broken)
    listed = await admin.get(ADMIN)

    assert ok.status_code == 200
    assert ok.json() == {"ok": True}
    assert bad.status_code == 400
    assert listed.json() == []


async def test_validate_accepts_revision_metadata(admin: httpx.AsyncClient) -> None:
    """取得した定義をrevision付きのまま検証できること"""
    created = await admin.post(ADMIN, json=flow_data("wf-1"))

    response = await admin.post(f"{ADMIN}/validate", json=created.json())

    assert response.json() == {"ok": True}


async def test_get_unknown_returns_404(admin: httpx.AsyncClient) -> None:
    """ないワークフローの取得・更新・削除は 404 になること"""
    get = await admin.get(f"{ADMIN}/none")
    put = await admin.put(f"{ADMIN}/none", json={**flow_data("none"), "revision": 1})
    delete = await admin.delete(f"{ADMIN}/none")

    assert (get.status_code, put.status_code, delete.status_code) == (404, 404, 404)


async def test_update_and_delete(admin: httpx.AsyncClient) -> None:
    """更新で内容が変わり、削除で消えること"""
    await admin.post(ADMIN, json=flow_data("wf-1"))
    changed = flow_data("wf-1", service_ids=["renamed"])

    updated = await admin.put(f"{ADMIN}/wf-1", json={**changed, "revision": 1})
    deleted = await admin.delete(f"{ADMIN}/wf-1")
    after = await admin.get(f"{ADMIN}/wf-1")

    assert updated.status_code == 200
    assert updated.json()["revision"] == 2
    assert updated.json()["serviceIds"] == ["renamed"]
    assert deleted.status_code == 204
    assert after.status_code == 404


async def test_update_rejects_stale_revision_without_overwriting(
    admin: httpx.AsyncClient,
) -> None:
    """同じrevisionからの2更新は先行だけ成功し、後続を409にすること"""
    created = await admin.post(ADMIN, json=flow_data("wf-1"))
    assert created.json()["revision"] == 1
    fetched = await admin.get(f"{ADMIN}/wf-1")
    assert fetched.json()["revision"] == 1

    first = await admin.put(
        f"{ADMIN}/wf-1",
        json={**flow_data("wf-1", service_ids=["first"]), "revision": 1},
    )
    stale = await admin.put(
        f"{ADMIN}/wf-1",
        json={**flow_data("wf-1", service_ids=["stale"]), "revision": 1},
    )
    current = await admin.get(f"{ADMIN}/wf-1")

    assert first.status_code == 200
    assert first.json()["revision"] == 2
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "revision_conflict"
    assert "別の画面" in stale.json()["detail"]["message"]
    assert current.json()["serviceIds"] == ["first"]
    assert current.json()["revision"] == 2


@pytest.mark.parametrize("revision", [None, 0, -1, True, "1"])
async def test_update_requires_positive_integer_revision(
    admin: httpx.AsyncClient, revision: object
) -> None:
    """更新のrevision欠落・不正値を400にすること"""
    await admin.post(ADMIN, json=flow_data("wf-1"))
    body = flow_data("wf-1")
    if revision is not None:
        body["revision"] = revision

    response = await admin.put(f"{ADMIN}/wf-1", json=body)

    assert response.status_code == 400
    assert "revision" in response.json()["detail"]


async def test_update_with_mismatched_id_returns_400(admin: httpx.AsyncClient) -> None:
    """本文の id とパスの id が違う更新は 400 になること"""
    await admin.post(ADMIN, json=flow_data("wf-1"))

    response = await admin.put(
        f"{ADMIN}/wf-1", json={**flow_data("wf-2"), "revision": 1}
    )

    assert response.status_code == 400


async def test_create_rejects_plaintext_secret(admin: httpx.AsyncClient) -> None:
    """平文の API キーを含む定義は、保存せずに 400 にし、値を応答に出さないこと"""
    properties = {
        "VENDOR": "OpenAI",
        "URL": "https://api.openai.com/v1",
        "API_KEY": "real-secret",
        "MODEL_NAME": "gpt",
    }

    created = await admin.post(ADMIN, json=flow_data("wf-1", properties=properties))
    listed = await admin.get(ADMIN)

    assert created.status_code == 400
    assert "API_KEY は平文です" in created.json()["detail"]
    assert "real-secret" not in created.text
    assert listed.json() == []


async def test_get_masks_plaintext_secret_left_in_store() -> None:
    """保存先に平文の秘密が残っていても、取得の応答では伏せること"""
    properties = {
        "VENDOR": "Echo",
        "URL": "http://echo.invalid",
        "API_KEY": "real-secret",
        "MODEL_NAME": "echo",
    }
    data = flow_data("wf-1", properties=properties)
    data["nodes"][1]["config"]["properties"]["VENDOR"] = "OpenAI"
    async with running_emulator(workflows=[data]) as (_, client):
        fetched = await client.get(f"{ADMIN}/wf-1")

    assert fetched.status_code == 200
    assert "real-secret" not in fetched.text


@pytest.mark.parametrize("body", [[], {"nodes": 5}, {"id": [1]}])
async def test_malformed_body_returns_400_not_500(
    admin: httpx.AsyncClient, body: object
) -> None:
    """形が壊れた本文は、作成・更新・検証のどれでも 500 でなく 400 になること"""
    await admin.post(ADMIN, json=flow_data("wf-1"))

    post = await admin.post(ADMIN, json=body)
    update_body = {**body, "revision": 1} if isinstance(body, dict) else body
    put = await admin.put(f"{ADMIN}/wf-1", json=update_body)
    validate = await admin.post(f"{ADMIN}/validate", json=body)

    assert (post.status_code, put.status_code, validate.status_code) == (400, 400, 400)


async def test_property_catalog_lists_names_for_both_nodes(
    admin: httpx.AsyncClient,
) -> None:
    """プロパティ名の候補が、生成AI・検索ごとに返り、秘密の名前に印が付くこと"""
    response = await admin.get("/admin/property-catalog")

    body = response.json()
    generative = {e["name"]: e["secret"] for e in body["generativeAi"]}
    retrieval = {e["name"]: e["secret"] for e in body["retrieval"]}
    embedding = {e["name"]: e["secret"] for e in body["embedding"]}
    assert response.status_code == 200
    assert embedding["VDB_PASSWORD"] is True
    assert "TENANT_ID" in embedding
    assert "OUTPUT_DIR" not in embedding
    assert generative["API_KEY"] is True
    assert generative["MODEL_NAME"] is False
    assert retrieval["VDB_PASSWORD"] is True
    assert "VDB_TABLE_NAME" in retrieval


async def test_property_catalog_excludes_reserved_names(
    admin: httpx.AsyncClient,
) -> None:
    """エミュレーターがジョブごとに決める名前は、候補に入らないこと"""
    body = (await admin.get("/admin/property-catalog")).json()

    generative = {e["name"] for e in body["generativeAi"]}
    retrieval = {e["name"] for e in body["retrieval"]}
    assert not generative & {
        "OUTPUT_DIR",
        "REASONING_OUTPUT_PATH",
        "TEXT_DATA_JSON_FILE_PATH",
    }
    assert not retrieval & {"OUTPUT_DIR", "TEXT_DATA_JSON_FILE_PATH"}


async def test_every_catalog_name_is_accepted_by_validation(
    admin: httpx.AsyncClient,
) -> None:
    """候補に出る名前は、検証で未知のプロパティとして弾かれないこと（候補と検証が食い違わない）"""
    body = (await admin.get("/admin/property-catalog")).json()
    unknown = "未知のプロパティ"

    for node_type, key in (
        ("llm", "generativeAi"),
        ("retrieval", "retrieval"),
    ):
        for entry in body[key]:
            data = flow_data("wf-1", retrieval=node_type == "retrieval")
            node = next(n for n in data["nodes"] if n["type"] == node_type)
            node["config"]["properties"][entry["name"]] = "x"
            response = await admin.post("/admin/workflows/validate", json=data)
            detail = response.json().get("detail", "")
            assert unknown not in detail, (node_type, entry["name"], detail)
    for entry in body["embedding"]:
        data = embedding_flow_data("wf-1", "sync")
        data["nodes"][1]["config"]["properties"][entry["name"]] = "x"
        response = await admin.post("/admin/workflows/validate", json=data)
        detail = response.json().get("detail", "")
        assert unknown not in detail, ("embedding", entry["name"], detail)


def _vendor_properties(vendor: dict[str, Any]) -> dict[str, str]:
    """VENDOR の候補を選んだときに画面が入れる値（既定値と隠す値）を作る。

    既定値が空の欄（ユーザーが入れる欄）は、検証を通る仮の値で埋める。

    Parameters
    ----------
    vendor : dict[str, Any]
        候補の 1 つ。

    Returns
    -------
    dict[str, str]
        プロパティ名 → 値。
    """
    filled = {
        field["name"]: field["default"]
        or (
            # DB には平文の秘密を保存できないため、秘密の欄は環境変数の参照で埋める
            f"${{{VDB_PASSWORD_ENV}}}"
            if field["secret"]
            else _PLACEHOLDER_VALUES.get(field["name"], "x")
        )
        for field in vendor["fields"]
    }
    return {**filled, **vendor["fixed"]}


# 既定値のない欄に入れる、検証を通る仮の値
_PLACEHOLDER_VALUES = {"URL": "https://example.invalid", "VDB_URL": "db.invalid:5432"}


async def test_property_catalog_lists_vendors(admin: httpx.AsyncClient) -> None:
    """VENDOR の候補が、生成AI・埋め込み・ベクトル DB ごとに返ること"""
    body = (await admin.get("/admin/property-catalog")).json()

    vendors = body["vendors"]
    generative = {v["name"]: v for v in vendors["generativeAi"]}
    assert list(generative) == ["OpenAI", "AzureOpenAI", "Bedrock", "Echo"]
    # 候補は、アダプターが実行できるものだけ（検証は通るが実行で失敗するものを出さない）
    assert set(generative) <= set(RUNNABLE_PROVIDERS)
    assert generative["Bedrock"]["id"] == "97"
    embedding = {v["name"]: v for v in vendors["embedding"]}
    assert list(embedding) == ["OpenAI", "AzureOpenAI", "Bedrock", "SecuAiGent", "Echo"]
    titan = {f["name"]: f["default"] for f in embedding["Bedrock"]["fields"]}
    assert titan["MODEL_NAME"] == "amazon.titan-embed-text-v1"
    assert {v["name"]: v["id"] for v in vendors["vectorDb"]} == {
        "PostgreSQL(PGVector)": "1",
        "Azure AI Search": "0",
    }
    pgvector = next(
        v for v in vendors["vectorDb"] if v["name"] == "PostgreSQL(PGVector)"
    )
    fields = {field["name"]: field["default"] for field in pgvector["fields"]}
    assert fields == {
        "VDB_URL": "secuaigent-onprem-db:5432",
        "VDB_USER_NAME": "secuaigent_onprem",
        "VDB_PASSWORD": "${SECUAIGENT_ONPREM_DB_PASSWORD}",
        "VDB_DATABASE_NAME": "secuaigent_onprem",
        "VDB_TABLE_NAME": "docs",
    }
    bedrock = {f["name"]: f for f in generative["Bedrock"]["fields"]}
    assert bedrock["API_KEY"]["default"] == "${BEDROCK_API_KEY}"
    assert bedrock["API_KEY"]["secret"] is True
    assert generative["Echo"]["fields"] == []
    assert generative["Echo"]["fixed"]["URL"] == "http://echo.invalid"
    assert {v["name"] for v in vendors["vectorDb"]} == {
        "PostgreSQL(PGVector)",
        "Azure AI Search",
    }


async def test_vendor_defaults_pass_validation(
    admin: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """どの VENDOR の候補の値で組んだノードも、検証を通ること（候補と検証が食い違わない）"""
    body = (await admin.get("/admin/property-catalog")).json()
    vendors = body["vendors"]
    # 既定値が参照する環境変数を、検証を通る値（URL の形）で置く
    for group in vendors.values():
        for vendor in group:
            for field in vendor["fields"]:
                for name in re.findall(r"\$\{(\w+)\}", field["default"]):
                    monkeypatch.setenv(name, "https://example.invalid")

    for vendor in vendors["generativeAi"]:
        properties = {"VENDOR": vendor["name"], **_vendor_properties(vendor)}
        data = flow_data("wf-vendor", properties=properties)
        response = await admin.post("/admin/workflows/validate", json=data)
        assert response.status_code == 200, (vendor["name"], response.json())
    for embedding in vendors["embedding"]:
        for vector_db in vendors["vectorDb"]:
            data = flow_data("wf-vendor", retrieval=True)
            node = next(n for n in data["nodes"] if n["type"] == "retrieval")
            node["config"]["properties"] = {
                "VENDOR": embedding["name"],
                **_vendor_properties(embedding),
                "VDB_VENDOR": vector_db["name"],
                **_vendor_properties(vector_db),
            }
            response = await admin.post("/admin/workflows/validate", json=data)
            assert response.status_code == 200, (
                embedding["name"],
                vector_db["name"],
                response.json(),
            )
            learn = embedding_flow_data(
                "wf-learn",
                "learn",
                properties={
                    "VENDOR": embedding["name"],
                    **_vendor_properties(embedding),
                    "VDB_VENDOR": vector_db["name"],
                    **_vendor_properties(vector_db),
                },
            )
            response = await admin.post("/admin/workflows/validate", json=learn)
            assert response.status_code == 200, (
                "embedding",
                embedding["name"],
                vector_db["name"],
                response.json(),
            )


def test_env_var_names_returns_names_without_values() -> None:
    """環境変数は、接続に使いそうな名前と、値があるかだけを返すこと（値は返さない）"""
    environ = {
        "BEDROCK_API_KEY": "secret-value",
        "EMPTY_PASSWORD": "",
        "AWS_SESSION_TOKEN": "session",
        "WAHA_STUDIO_DATABASE_URL": "postgresql://user:pass@db/app",
        "GPG_KEY": "base-image-key",
        "PATH": "/usr/bin",
    }

    names = env_var_names(environ)

    assert names == [
        {"name": "BEDROCK_API_KEY", "set": True},
        {"name": "EMPTY_PASSWORD", "set": False},
    ]
    assert "secret-value" not in str(names)


async def test_property_catalog_lists_env_var_names(
    admin: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """候補の API に、設定された環境変数の名前が載り、値は載らないこと"""
    monkeypatch.setenv("SAMPLE_CATALOG_API_KEY", "do-not-leak")

    response = await admin.get("/admin/property-catalog")

    assert {"name": "SAMPLE_CATALOG_API_KEY", "set": True} in response.json()["envVars"]
    assert "do-not-leak" not in response.text


async def test_create_flow_workflow_returns_201_and_masks_secrets(
    admin: httpx.AsyncClient,
) -> None:
    """版 3 の作成が 201 になり、取得で、config.properties の API キーが伏せられること"""
    properties = {
        "VENDOR": "Echo",
        "URL": "http://echo.invalid",
        "API_KEY": "real-secret",
        "MODEL_NAME": "echo",
    }

    created = await admin.post(ADMIN, json=flow_data("polish", properties=properties))
    fetched = await admin.get(f"{ADMIN}/polish")

    assert created.status_code == 201
    assert "real-secret" not in created.text
    assert "real-secret" not in fetched.text
    assert fetched.json()["version"] == 3


async def test_create_flow_with_unusable_source_returns_400(
    admin: httpx.AsyncClient,
) -> None:
    """版 3 で、後ろのノードを入力に選ぶと、400 になり、どのノードかが detail に入ること"""
    data = flow_data("polish")
    data["nodes"][1]["config"]["source"] = "polish"

    response = await admin.post(ADMIN, json=data)

    assert response.status_code == 400
    assert "ノード「draft」" in response.json()["detail"]


async def test_create_rag_check_flow_returns_201(admin: httpx.AsyncClient) -> None:
    """検索・条件分岐・2 つの終了を持つ版 3 を、作成できること"""
    response = await admin.post(ADMIN, json=rag_check_flow_data())

    assert response.status_code == 201
    assert response.json()["version"] == 3


async def test_create_flow_with_branch_missing_false_edge_returns_400(
    admin: httpx.AsyncClient,
) -> None:
    """条件分岐の「いいえ」の線がない定義は、400 になり、理由が detail に入ること"""
    data = rag_check_flow_data()
    data["edges"].pop()

    response = await admin.post(ADMIN, json=data)

    assert response.status_code == 400
    assert "1 本ずつ" in response.json()["detail"]


async def test_run_returns_the_answer_of_the_saved_workflow(
    admin: httpx.AsyncClient,
) -> None:
    """保存したワークフローを、質問で試し実行して、回答が返ること"""
    await admin.post(ADMIN, json=flow_data("polish"))

    response = await admin.post(f"{ADMIN}/polish/run", json={"question": "旅費は？"})

    assert response.status_code == 200
    body = response.json()
    assert "旅費は？" in body["output"]
    assert body["error"] is None
    assert [step["nodeId"] for step in body["steps"]] == [
        "start",
        "draft",
        "polish",
        "end",
    ]


async def test_run_returns_steps_and_error_when_a_node_fails(
    admin: httpx.AsyncClient,
) -> None:
    """ノードが失敗しても 200 で、理由と、失敗したノードまでの記録が返ること"""
    await admin.post(ADMIN, json=rag_check_flow_data())

    response = await admin.post(f"{ADMIN}/rag-check/run", json={"question": "旅費は？"})

    assert response.status_code == 200
    body = response.json()
    assert body["output"] is None
    assert body["error"].startswith("ノード「検索」")
    assert body["steps"][-1]["nodeId"] == "ret"
    assert "error" in body["steps"][-1]


async def test_run_unknown_workflow_returns_404(admin: httpx.AsyncClient) -> None:
    """ないワークフローの試し実行は 404 になること"""
    response = await admin.post(f"{ADMIN}/none/run", json={"question": "x"})

    assert response.status_code == 404


@pytest.mark.parametrize(
    "body",
    [{"question": "   "}, {"question": "あ" * 4001}, {"question": 1}, {}, [1]],
)
async def test_run_rejects_invalid_question_with_400(
    admin: httpx.AsyncClient, body: object
) -> None:
    """空・長すぎる・文字列でない質問は、動かさずに 400 になること"""
    await admin.post(ADMIN, json=flow_data("polish"))

    response = await admin.post(f"{ADMIN}/polish/run", json=body)

    assert response.status_code == 400


async def test_run_response_never_contains_the_api_key(
    admin: httpx.AsyncClient,
) -> None:
    """試し実行の応答に、APIキーが出ないこと"""
    properties = {
        "VENDOR": "Echo",
        "URL": "http://echo.invalid",
        "API_KEY": "real-secret",
        "MODEL_NAME": "echo",
    }
    await admin.post(ADMIN, json=flow_data("polish", properties=properties))

    response = await admin.post(f"{ADMIN}/polish/run", json={"question": "x"})

    assert "real-secret" not in response.text


def _attachment_flow(*, include_attachment: bool = True) -> dict[str, Any]:
    """下書きのノードで、添付ファイル・会話履歴を渡す推敲のワークフローを作る。

    Parameters
    ----------
    include_attachment : bool
        下書きのノードの「添付ファイルを渡す」。

    Returns
    -------
    dict[str, Any]
        保存の形の定義。
    """
    data = flow_data("polish")
    data["nodes"][1]["config"].update(
        includeAttachment=include_attachment, includeHistory=True
    )
    return data


def _values(step: dict[str, Any], key: str) -> dict[str, str]:
    """試し実行の記録の 1 ステップから、ラベル → 値を取り出す。

    Parameters
    ----------
    step : dict[str, Any]
        記録の 1 ステップ。
    key : str
        `inputs` か `outputs`。

    Returns
    -------
    dict[str, str]
        ラベル → 値。
    """
    return {item["label"]: item["value"] for item in step[key]}


async def test_run_passes_attachment_and_history_to_llm(
    admin: httpx.AsyncClient,
) -> None:
    """試し実行で送った添付ファイル・会話履歴が、渡す設定の生成AI に渡ること"""
    await admin.post(ADMIN, json=_attachment_flow())
    body = {
        "question": "添付を読んで",
        "attachment": {
            "filename": "memo.txt",
            "contentType": "text/plain",
            "data": base64.b64encode("予約番号は SK-7731".encode()).decode(),
        },
        "history": [
            {"role": "USER", "content": "こんにちは"},
            {"role": "ASSISTANT", "content": "ご用件は？"},
        ],
    }

    response = await admin.post(f"{ADMIN}/polish/run", json=body)

    assert response.status_code == 200
    start, draft, polish, _ = response.json()["steps"]
    assert _values(start, "outputs")["添付ファイル"] == (
        f"memo.txt（text/plain、{len('予約番号は SK-7731'.encode())} バイト）"
    )
    assert _values(start, "outputs")["会話履歴"] == (
        '[{"role":"USER","content":"こんにちは"},'
        '{"role":"ASSISTANT","content":"ご用件は？"}]'
    )
    assert _values(draft, "inputs")["添付ファイル"] == "渡した"
    assert _values(draft, "inputs")["会話履歴"] == "渡した"
    # 渡さない設定のノードには渡らない
    assert _values(polish, "inputs")["添付ファイル"] == "渡していない"


async def test_run_without_attachment_records_none(admin: httpx.AsyncClient) -> None:
    """添付ファイル・会話履歴を省くと、今までどおり質問だけで動き「なし」と記録すること"""
    await admin.post(ADMIN, json=_attachment_flow())

    response = await admin.post(
        f"{ADMIN}/polish/run", json={"question": "x", "attachment": None, "history": []}
    )

    assert response.status_code == 200
    start = response.json()["steps"][0]
    assert _values(start, "outputs")["添付ファイル"] == "なし"
    assert _values(start, "outputs")["会話履歴"] == "なし"


@pytest.mark.parametrize(
    "attachment",
    [
        "memo.txt",
        {"filename": "a.txt"},
        {"filename": 1, "data": "eA=="},
        {"filename": "a.txt", "data": "これは base64 ではない"},
        {"filename": "a.txt", "data": ""},
        {"filename": "a.txt", "data": "A" * (28 * 1024 * 1024)},
    ],
)
async def test_run_rejects_invalid_attachment_with_400(
    admin: httpx.AsyncClient, attachment: object
) -> None:
    """形が違う・base64 でない・空・大きすぎる添付ファイルは、動かさずに 400 になること"""
    await admin.post(ADMIN, json=_attachment_flow())

    response = await admin.post(
        f"{ADMIN}/polish/run", json={"question": "x", "attachment": attachment}
    )

    assert response.status_code == 400


@pytest.mark.parametrize(
    "history",
    [
        {"role": "USER", "content": "x"},
        [{"role": "SYSTEM", "content": "x"}],
        [{"role": "USER", "content": 1}],
        ["こんにちは"],
        [{"role": "USER", "content": "あ" * 4001}],
        [{"role": "USER", "content": "x"}] * 51,
    ],
)
async def test_run_rejects_invalid_history_with_400(
    admin: httpx.AsyncClient, history: object
) -> None:
    """配列でない・役割が違う・本文が文字列でない・長すぎる・多すぎる会話履歴は 400 になること"""
    await admin.post(ADMIN, json=_attachment_flow())

    response = await admin.post(
        f"{ADMIN}/polish/run", json={"question": "x", "history": history}
    )

    assert response.status_code == 400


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
    """ベクトル DB の代わり。同期の SELECT に、決めた行を返し、SQL を記録する。"""

    def __init__(self, rows: list[tuple[str, str, str]]) -> None:
        """返す行を受け取る。

        Parameters
        ----------
        rows : list[tuple[str, str, str]]
            同期で返す行（パス・パート ID・ファイル ID）。
        """
        self.rows = rows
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


@asynccontextmanager
async def _admin_with_db(
    workflows: list[dict[str, Any]], connection: _FakeConnection
) -> AsyncIterator[httpx.AsyncClient]:
    """偽のベクトル DB につなぐエミュレーターを起動する。

    Parameters
    ----------
    workflows : list[dict[str, Any]]
        保存場所に入れておくワークフロー。
    connection : _FakeConnection
        削除・同期で使う偽の接続。

    Yields
    ------
    httpx.AsyncClient
        クライアント。
    """
    app = create_app(
        make_settings(),
        store=MemoryStore(workflows),
        connection_opener=lambda config: connection,
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://waha.test",
            headers=ADMIN_AUTH_HEADERS,
        ) as client:
            yield client


async def test_run_sync_returns_tsv_and_steps() -> None:
    """同期のワークフローを start・end で試し実行すると、server-local と同じ TSV が返ること"""
    connection = _FakeConnection([("/fs/a.md", "1", "f-1")])
    async with _admin_with_db([embedding_flow_data("kb-sync", "sync")], connection) as (
        client
    ):
        response = await client.post(
            f"{ADMIN}/kb-sync/run", json={"start": "0", "end": "100"}
        )

    assert response.status_code == 200
    body = response.json()
    assert body["error"] is None
    assert body["output"] == '"/fs/a.md"\t"1"\t"f-1"\r\n'
    assert body["serviceId"] == "kb-sync"
    assert [step["nodeId"] for step in body["steps"]] == ["start", "embed", "end"]
    assert "start=0" in body["steps"][0]["outputs"][1]["value"]


@pytest.mark.parametrize(
    ("operation", "body", "message"),
    [
        ("learn", {}, "file"),
        ("delete", {}, "partIds"),
        ("sync", {}, "start"),
        ("delete", {"partIds": "1"}, "partIds"),
    ],
)
async def test_run_embedding_without_required_input_returns_400(
    admin: httpx.AsyncClient, operation: str, body: dict[str, Any], message: str
) -> None:
    """学習・削除・同期の試し実行で、要る入力がなければ 400 になること"""
    await admin.post(ADMIN, json=embedding_flow_data("kb", operation))

    response = await admin.post(f"{ADMIN}/kb/run", json=body)

    assert response.status_code == 400
    assert message in response.json()["detail"]


async def test_run_wildcard_workflow_requires_valid_suffix() -> None:
    """サービス ID が末尾 * のワークフローは、接尾辞がないと 400、不正でも 400、
    正しければ接尾辞を入れた保存先で動くこと"""
    data = embedding_flow_data("kb-sync-template", "sync", service_ids=["kb-sync-*"])
    data["nodes"][1]["config"]["properties"]["VDB_TABLE_NAME"] = "docs_{name}"
    connection = _FakeConnection([])
    async with _admin_with_db([data], connection) as client:
        url = f"{ADMIN}/kb-sync-template/run"
        missing = await client.post(url, json={"start": "0", "end": "10"})
        invalid = await client.post(
            url, json={"start": "0", "end": "10", "suffix": "HR-dept"}
        )
        ok = await client.post(url, json={"start": "0", "end": "10", "suffix": "hr"})

    assert missing.status_code == 400
    assert "接尾辞" in missing.json()["detail"]
    assert invalid.status_code == 400
    assert ok.status_code == 200
    assert ok.json()["serviceId"] == "kb-sync-hr"
    assert any("docs_hr" in query for query in connection.queries)


async def test_create_embedding_workflow_lists_kind(admin: httpx.AsyncClient) -> None:
    """学習のワークフローを作ると、一覧の種類が learn になること"""
    created = await admin.post(ADMIN, json=embedding_flow_data("kb-learn", "learn"))
    listed = await admin.get(ADMIN)

    assert created.status_code == 201
    assert listed.json()[0]["kind"] == "learn"


# ---- 保存したワークフローを、server-local と同じ execute の経路で動かす ----

QUESTION = "出張旅費の精算期限は？"


async def _ask(client: httpx.AsyncClient, service_id: str) -> tuple[str, str]:
    """質問を入れて execute し、result と outputfile を返す。

    Parameters
    ----------
    client : httpx.AsyncClient
        エミュレーターのクライアント。
    service_id : str
        execute のサービス ID。

    Returns
    -------
    tuple[str, str]
        execute の応答（完了まで待つ）と、outputfile の中身（なければ空）。
    """
    session_id = await start_session(client)
    await upload(client, session_id, "question", QUESTION.encode())
    executed = await client.get(
        f"{API}/execute/{service_id}", params={"sessionid": session_id}
    )
    output = await client.get(
        f"{API}/download/outputfile", params={"sessionid": session_id}
    )
    return executed.text, output.text if output.status_code == 200 else ""


async def test_execute_runs_saved_workflow() -> None:
    """保存したワークフローのサービス ID で execute すると、その回答が outputfile で返ること"""
    provider = ScriptedProvider()
    async with running_emulator(provider=provider, workflows=[]) as (_, client):
        await client.post(ADMIN, json=flow_data("wf-1", service_ids=["assistant-1"]))

        executed, output = await _ask(client, "assistant-1")

    assert executed == "SUCCESS"
    assert json.loads(output)["answer"] == provider.answer
    assert (
        provider.received[0].last_user_text()
        == f"次の質問に回答してください\n\n{QUESTION}"
    )


async def test_execute_reflects_update_and_delete_without_restart() -> None:
    """更新・削除が、再起動なしで execute に反映され、登録がなくなれば失敗になること"""
    provider = ScriptedProvider()
    async with running_emulator(provider=provider, workflows=[]) as (_, client):
        await client.post(ADMIN, json=flow_data("wf-1", service_ids=["old"]))
        await client.put(
            f"{ADMIN}/wf-1",
            json={**flow_data("wf-1", service_ids=["new"]), "revision": 1},
        )
        old_executed, _ = await _ask(client, "old")
        _, new_output = await _ask(client, "new")
        await client.delete(f"{ADMIN}/wf-1")
        deleted_executed, _ = await _ask(client, "new")

    assert old_executed.startswith("FAILURE: サービス ID「old」のワークフローが登録")
    assert json.loads(new_output)["answer"] == provider.answer
    assert deleted_executed.startswith("FAILURE: サービス ID「new」")


async def test_exact_service_id_takes_precedence_over_catch_all() -> None:
    """受け皿（*）があっても、同じサービス ID を登録したワークフローが動き、消すと受け皿に戻ること"""
    provider = SequenceProvider(answers=["保存", "推敲", "受け皿"])
    async with running_emulator(provider=provider) as (_, client):
        await client.post(ADMIN, json=flow_data("wf-1", service_ids=["svc"]))
        saved, _ = await _ask(client, "svc")
        await client.delete(f"{ADMIN}/wf-1")
        after, after_output = await _ask(client, "svc")

    assert saved == "SUCCESS"
    assert after == "SUCCESS"
    first, _, catch_all = provider.received
    assert first.last_user_text().startswith("次の質問に回答してください")
    assert catch_all.last_user_text() == QUESTION
    assert json.loads(after_output)["answer"] == "受け皿"


async def test_saved_workflows_survive_restart() -> None:
    """再起動しても、保存したワークフローが execute で動くこと（保存場所に残る）"""
    store = MemoryStore()
    async with running_emulator(store=store) as (_, client):
        await client.post(ADMIN, json=flow_data("wf-1", service_ids=["svc"]))

    provider = ScriptedProvider()
    async with running_emulator(provider=provider, store=store) as (_, client):
        executed, output = await _ask(client, "svc")

    assert executed == "SUCCESS"
    assert json.loads(output)["answer"] == provider.answer


@asynccontextmanager
async def _emulator_with_retrieval(
    store: MemoryStore, provider: ScriptedProvider, search: FakeSearchClient
) -> AsyncIterator[httpx.AsyncClient]:
    """偽の検索・偽のプロバイダで動くエミュレーターを起動する。

    Parameters
    ----------
    store : MemoryStore
        ワークフローの保存場所。
    provider : ScriptedProvider
        偽のプロバイダ。
    search : FakeSearchClient
        偽のベクトル検索。

    Yields
    ------
    httpx.AsyncClient
        クライアント。
    """
    app = create_app(
        make_settings(),
        store=store,
        chat_runtime_factory=provider.chat_runtime_factory,
        retrieval_runtime_factory=retrieval_runtime_factory(search),
    )
    try:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://waha.test",
                headers=ADMIN_AUTH_HEADERS,
            ) as client:
                yield client
    finally:
        provider.release()


async def test_execute_runs_retrieval_then_generative_ai() -> None:
    """検索ノードのあるワークフローが、検索 → 生成AI の順に動き、引用資料が回答に付くこと"""
    provider = ScriptedProvider()
    search = FakeSearchClient()
    async with _emulator_with_retrieval(MemoryStore(), provider, search) as client:
        created = await client.post(
            ADMIN, json=flow_data("rag", retrieval=True, service_ids=["rag-svc"])
        )
        executed, output = await _ask(client, "rag-svc")

    assert created.status_code == 201
    assert executed == "SUCCESS"
    assert len(search.calls) == 1
    answer = json.loads(output)
    assert answer["answer"] == provider.answer
    assert answer["references"]


async def test_execute_failure_prefixes_retrieval_node_name() -> None:
    """検索の失敗理由に、検索ノードの名前が付くこと"""
    provider = ScriptedProvider()

    class _Broken(FakeSearchClient):
        """検索で失敗する偽の DB。"""

        def search(self, *args: object, **kwargs: object) -> list:  # type: ignore[type-arg]
            """必ず失敗する。

            Parameters
            ----------
            *args : object
                使わない。
            **kwargs : object
                使わない。

            Raises
            ------
            RuntimeError
                常に。
            """
            raise RuntimeError("db down")

    async with _emulator_with_retrieval(MemoryStore(), provider, _Broken()) as client:
        await client.post(
            ADMIN, json=flow_data("rag", retrieval=True, service_ids=["rag-svc"])
        )
        executed, _ = await _ask(client, "rag-svc")

    assert executed.startswith(
        "FAILURE: ノード「検索」: 検索アダプタの実行に失敗しました"
    )


async def test_execute_runs_saved_flow_workflow_with_two_llm_calls() -> None:
    """保存した推敲を execute で動かすと、2 回目に 1 回目の回答が線で渡り、最終回答が返ること"""
    provider = SequenceProvider(answers=["下書きの本文", "推敲した回答"])
    async with running_emulator(provider=provider, workflows=[]) as (_, client):
        created = await client.post(
            ADMIN, json=flow_data("polish", service_ids=["polish-svc"])
        )
        executed, output = await _ask(client, "polish-svc")

    assert created.status_code == 201
    assert executed == "SUCCESS"
    assert json.loads(output)["answer"] == "推敲した回答"
    first, second = provider.received
    assert first.last_user_text() == f"次の質問に回答してください\n\n{QUESTION}"
    assert second.last_user_text() == "次の下書きの誤りを直してください\n\n下書きの本文"


async def test_execute_flow_failure_names_the_failed_node() -> None:
    """生成AI が失敗したとき、失敗理由に、ノードの名前が付くこと"""
    provider = ScriptedProvider(reasoning=[], error=RuntimeError("boom"))
    async with running_emulator(provider=provider, workflows=[]) as (_, client):
        await client.post(ADMIN, json=flow_data("polish", service_ids=["polish-svc"]))

        executed, _ = await _ask(client, "polish-svc")

    assert executed.startswith(
        "FAILURE: ノード「下書き」: 生成AIアダプタの実行に失敗しました"
    )


async def test_execute_runs_saved_rag_check_flow_for_both_branches() -> None:
    """根拠チェック（検索・判定・条件分岐）を execute で動かし、判定が OK なら引用元つきの回答、
    NG なら固定の文が返ること"""
    search = FakeSearchClient()
    store = MemoryStore()
    ok_provider = SequenceProvider(answers=["精算は5営業日以内です", "OK"])
    async with _emulator_with_retrieval(store, ok_provider, search) as client:
        created = await client.post(
            ADMIN, json=rag_check_flow_data(service_ids=["rag-check-svc"])
        )
        ok_executed, ok_output = await _ask(client, "rag-check-svc")

    ng_provider = SequenceProvider(answers=["根拠のない回答", "NG"])
    async with _emulator_with_retrieval(store, ng_provider, search) as client:
        ng_executed, ng_output = await _ask(client, "rag-check-svc")

    assert created.status_code == 201
    assert ok_executed == "SUCCESS"
    assert json.loads(ok_output)["answer"] == "精算は5営業日以内です"
    assert len(json.loads(ok_output)["references"]) == 2
    assert ng_executed == "SUCCESS"
    assert (
        json.loads(ng_output)["answer"]
        == "根拠となる文書が見つからず、お答えできません"
    )


def test_catalog_embedding_vendors_keep_tenant_id() -> None:
    """埋め込みのどの VENDOR にもテナント ID の欄があること（VENDOR を替えても外れず、削除で使える）"""
    from waha_emulator.workflows.catalog import property_catalog

    vendors = property_catalog()["vendors"]["embedding"]

    for vendor in vendors:
        tenant = [f for f in vendor["fields"] if f["name"] == "TENANT_ID"]
        assert tenant, vendor["name"]
        assert tenant[0]["default"] == "tenant-default"


async def test_migration_is_validated_and_does_not_save(
    admin: httpx.AsyncClient,
) -> None:
    """旧版を保存せず変換し、新版を再変換して壊さない。"""
    before = await admin.get(ADMIN)
    response = await admin.post(f"{ADMIN}/migrate", json=flow_data("wf-migrate"))
    assert response.status_code == 200
    result = response.json()
    assert result["version"] == 4
    assert (await admin.get(ADMIN)).json() == before.json()
    assert (await admin.post(f"{ADMIN}/migrate", json=result)).status_code == 400
    assert (await admin.post(f"{ADMIN}/migrate", json=[])).status_code == 400


async def test_migration_preserves_revision_metadata(admin: httpx.AsyncClient) -> None:
    """取得済みの旧定義を移行しても更新用revisionを失わないこと"""
    body = {**flow_data("wf-migrate"), "revision": 8}

    response = await admin.post(f"{ADMIN}/migrate?target_version=5", json=body)

    assert response.status_code == 200
    assert response.json()["revision"] == 8


@pytest.mark.parametrize("invalid_type", [[], {}, 1, None])
async def test_invalid_node_type_returns_bad_request(
    admin: httpx.AsyncClient, invalid_type: Any
) -> None:
    """不正なノード型は処理を壊さず 400 で拒否する。"""
    from waha_emulator.workflows.flow_migration import migrate_v3

    for graph in (flow_data("wf-invalid"), migrate_v3(flow_data("wf-invalid"))):
        graph["nodes"][0]["type"] = invalid_type
        response = await admin.post(f"{ADMIN}/validate", json=graph)
        assert response.status_code == 400
        assert "type" in response.json()["detail"]
