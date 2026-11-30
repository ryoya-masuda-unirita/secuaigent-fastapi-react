import base64
import copy
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from generative_ai_adapter.vendor import RUNNABLE_PROVIDERS

from tests.conftest import make_settings, running_emulator
from tests.studio_support import flow_data, graph_data, rag_check_flow_data
from waha_emulator.studio.catalog import env_var_names

ADMIN = "/admin/workflows"


@pytest.fixture
async def admin(tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    """保存先を指定して起動したエミュレーターにつないだクライアント。

    Parameters
    ----------
    tmp_path : Path
        保存先。

    Yields
    ------
    httpx.AsyncClient
        クライアント。
    """
    async with running_emulator(make_settings(WAHA_STUDIO_DIR=str(tmp_path))) as (
        _,
        client,
    ):
        yield client


async def test_admin_api_is_disabled_without_studio_dir() -> None:
    """保存先を設定しないと、管理用 API が載らず 404 になること"""
    async with running_emulator() as (_, client):
        response = await client.get(ADMIN)

    assert response.status_code == 404


async def test_create_then_get_and_list(admin: httpx.AsyncClient) -> None:
    """作成すると 201 で定義が返り、取得・一覧で読めること"""
    created = await admin.post(ADMIN, json=graph_data("wf-1"))
    fetched = await admin.get(f"{ADMIN}/wf-1")
    listed = await admin.get(ADMIN)

    assert created.status_code == 201
    assert fetched.status_code == 200
    assert fetched.json()["id"] == "wf-1"
    assert listed.json() == [
        {"id": "wf-1", "name": "ワークフロー wf-1", "serviceIds": ["wf-1"]}
    ]


async def test_create_invalid_definition_returns_400_with_reason(
    admin: httpx.AsyncClient,
) -> None:
    """不正な定義は 400 になり、理由が detail に入ること"""
    data = graph_data("wf-1")
    data["edges"] = []

    response = await admin.post(ADMIN, json=data)

    assert response.status_code == 400
    assert "つなぎ方が不正" in response.json()["detail"]


async def test_create_duplicate_returns_409(admin: httpx.AsyncClient) -> None:
    """id の重複とサービス ID の重複は 409 になること"""
    await admin.post(ADMIN, json=graph_data("wf-1", service_ids=["svc"]))

    same_id = await admin.post(ADMIN, json=graph_data("wf-1", service_ids=["x"]))
    same_service = await admin.post(ADMIN, json=graph_data("wf-2", service_ids=["svc"]))

    assert same_id.status_code == 409
    assert same_service.status_code == 409


async def test_validate_endpoint_does_not_save(admin: httpx.AsyncClient) -> None:
    """検証は ok を返すだけで保存せず、不正は 400 になること（{id} のパスと衝突しないこと）"""
    ok = await admin.post(f"{ADMIN}/validate", json=graph_data("wf-1"))
    broken = copy.deepcopy(graph_data("wf-1"))
    broken["nodes"] = []
    bad = await admin.post(f"{ADMIN}/validate", json=broken)
    listed = await admin.get(ADMIN)

    assert ok.status_code == 200
    assert ok.json() == {"ok": True}
    assert bad.status_code == 400
    assert listed.json() == []


async def test_get_unknown_returns_404(admin: httpx.AsyncClient) -> None:
    """ないワークフローの取得・更新・削除は 404 になること"""
    get = await admin.get(f"{ADMIN}/none")
    put = await admin.put(f"{ADMIN}/none", json=graph_data("none"))
    delete = await admin.delete(f"{ADMIN}/none")

    assert (get.status_code, put.status_code, delete.status_code) == (404, 404, 404)


async def test_update_and_delete(admin: httpx.AsyncClient) -> None:
    """更新で内容が変わり、削除で消えること"""
    await admin.post(ADMIN, json=graph_data("wf-1"))
    changed = graph_data("wf-1", service_ids=["renamed"])

    updated = await admin.put(f"{ADMIN}/wf-1", json=changed)
    deleted = await admin.delete(f"{ADMIN}/wf-1")
    after = await admin.get(f"{ADMIN}/wf-1")

    assert updated.status_code == 200
    assert updated.json()["serviceIds"] == ["renamed"]
    assert deleted.status_code == 204
    assert after.status_code == 404


async def test_update_with_mismatched_id_returns_400(admin: httpx.AsyncClient) -> None:
    """本文の id とパスの id が違う更新は 400 になること"""
    await admin.post(ADMIN, json=graph_data("wf-1"))

    response = await admin.put(f"{ADMIN}/wf-1", json=graph_data("wf-2"))

    assert response.status_code == 400


async def test_responses_mask_secrets(admin: httpx.AsyncClient) -> None:
    """作成・取得の応答で、API キーが伏せられること"""
    properties = {
        "VENDOR": "Echo",
        "URL": "http://echo.invalid",
        "API_KEY": "real-secret",
        "MODEL_NAME": "echo",
    }

    created = await admin.post(ADMIN, json=graph_data("wf-1", properties=properties))
    fetched = await admin.get(f"{ADMIN}/wf-1")

    assert "real-secret" not in created.text
    assert "real-secret" not in fetched.text


@pytest.mark.parametrize("body", [[], {"nodes": 5}, {"id": [1]}])
async def test_malformed_body_returns_400_not_500(
    admin: httpx.AsyncClient, body: object
) -> None:
    """形が壊れた本文は、作成・更新・検証のどれでも 500 でなく 400 になること"""
    await admin.post(ADMIN, json=graph_data("wf-1"))

    post = await admin.post(ADMIN, json=body)
    put = await admin.put(f"{ADMIN}/wf-1", json=body)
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
    assert response.status_code == 200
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
        ("generative-ai", "generativeAi"),
        ("retrieval", "retrieval"),
    ):
        for entry in body[key]:
            data = graph_data("wf-1", retrieval=node_type == "retrieval")
            node = next(n for n in data["nodes"] if n["type"] == node_type)
            node["properties"][entry["name"]] = "x"
            response = await admin.post("/admin/workflows/validate", json=data)
            detail = response.json().get("detail", "")
            assert unknown not in detail, (node_type, entry["name"], detail)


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
        field["name"]: field["default"] or _PLACEHOLDER_VALUES.get(field["name"], "x")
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
    assert {v["name"]: v["id"] for v in vendors["vectorDb"]} == {
        "PostgreSQL(PGVector)": "1",
        "Azure AI Search": "0",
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
            data = graph_data("wf-vendor", retrieval=True)
            node = next(n for n in data["nodes"] if n["type"] == "retrieval")
            node["properties"] = {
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
