"""設定ファイルの定義を版 3 のワークフローにする取り込み（scripts/import_legacy_workflows.py）のテスト。"""

import json
import urllib.error
from pathlib import Path
from typing import Any, Self

import pytest

from scripts.import_legacy_workflows import (
    ADMIN_AUTH_HEADER,
    ADMIN_AUTH_KEY_ENV,
    convert_config,
    load_definitions,
    main,
    post_workflow,
    workflow_id,
)
from tests.fake_store import MemoryStore
from waha_emulator.workflows.flow import compile_flow, parse_flow
from waha_emulator.workflows.service import StudioService
from waha_emulator.workflows.service_ids import WorkflowKind

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_DIRS = (
    REPO_ROOT / "onprem" / "workflows" / "bedrock",
    REPO_ROOT / "waha-emulator" / "examples" / "echo",
)


class _Response:
    """urlopenのcontext managerと最小応答を再現する。"""

    status = 201

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self) -> bytes:
        return b"{}"


def test_post_workflow_sends_admin_key_in_header_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """取り込みは環境変数の管理キーをヘッダーだけに設定すること"""
    secret = "admin-key-that-is-never-put-in-the-url"
    seen: dict[str, str] = {}

    def fake_urlopen(request: urllib.request.Request, *, timeout: int) -> _Response:
        seen["url"] = request.full_url
        seen["key"] = request.get_header(ADMIN_AUTH_HEADER.capitalize()) or ""
        seen["timeout"] = str(timeout)
        return _Response()

    monkeypatch.setenv(ADMIN_AUTH_KEY_ENV, secret)
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    status, _ = post_workflow("http://waha.test", {"id": "wf"})

    assert status == 201
    assert seen["key"] == secret
    assert secret not in seen["url"]


def test_post_workflow_requires_admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """管理キー未設定ではAPIを呼ばないこと"""
    monkeypatch.delenv(ADMIN_AUTH_KEY_ENV, raising=False)

    with pytest.raises(ValueError, match=ADMIN_AUTH_KEY_ENV):
        post_workflow("http://waha.test", {"id": "wf"})


ENVIRON = {
    "BEDROCK_API_KEY": "bedrock-key",
    "SECUAIGENT_ONPREM_DB_PASSWORD": "secuaigent_onprem_password",
}
BEDROCK = {
    "VENDOR": "Bedrock",
    "URL": "https://bedrock-mantle.ap-northeast-1.api.aws/anthropic",
    "API_KEY": "${BEDROCK_API_KEY}",
    "MODEL_NAME": "anthropic.claude-haiku-4-5",
}
EMBEDDING = {
    "VENDOR": "Bedrock",
    "URL": "https://bedrock-runtime.ap-northeast-1.amazonaws.com",
    "API_KEY": "${BEDROCK_API_KEY}",
    "MODEL_NAME": "amazon.titan-embed-text-v1",
    "TENANT_ID": "tenant-default",
    "VDB_VENDOR": "PostgreSQL(PGVector)",
    "VDB_URL": "secuaigent-onprem-db:5432",
    "VDB_USER_NAME": "secuaigent_onprem",
    "VDB_PASSWORD": "secuaigent_onprem_password",
    "VDB_DATABASE_NAME": "secuaigent_onprem",
    "VDB_TABLE_NAME": "docs",
}


def _config() -> dict[str, Any]:
    """Bedrock の例と同じ形の設定ファイル（チャット・RAG・学習・ひな形）を作る。

    Returns
    -------
    dict[str, Any]
        設定ファイルの JSON。
    """
    return {
        "default": {"outputType": 0, "properties": dict(BEDROCK)},
        "services": {
            "bedrock-rag": {
                "outputType": 1,
                "properties": dict(BEDROCK),
                "retrieval": {"properties": {**EMBEDDING, "SEARCH_COUNT": "5"}},
            },
            "kb-learn": {
                "adapter": "embedding",
                "operation": "learn",
                "defaultSplitLength": 800,
                "properties": dict(EMBEDDING),
            },
            "kb-learn-add": {
                "adapter": "embedding",
                "operation": "learn",
                "outputType": 1,
                "properties": dict(EMBEDDING),
            },
            "kb-delete-*": {
                "adapter": "embedding",
                "operation": "delete",
                "properties": {**EMBEDDING, "VDB_TABLE_NAME": "docs_{name}"},
            },
        },
    }


def _by_id(workflows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """ワークフローを ID で引けるようにする。

    Parameters
    ----------
    workflows : list[dict[str, Any]]
        ワークフロー。

    Returns
    -------
    dict[str, dict[str, Any]]
        ID → ワークフロー。
    """
    return {w["id"]: w for w in workflows}


def test_convert_default_becomes_catch_all_chat() -> None:
    """default は、サービス ID「*」の受け皿のチャット（開始 → 生成AI → 終了）になること"""
    flow = parse_flow(_by_id(convert_config(_config()).workflows)["default"])

    assert flow.service_ids == ("*",)
    assert flow.kind == WorkflowKind.CHAT
    assert [n.type for n in flow.nodes] == ["start", "llm", "end"]
    llm = flow.node("answer").config
    assert llm["includeHistory"] and llm["includeAttachment"]
    assert llm["properties"] == BEDROCK


def test_convert_rag_becomes_retrieval_then_llm() -> None:
    """retrieval のある定義は、開始 → 検索 → 生成AI → 終了になること"""
    flow = parse_flow(_by_id(convert_config(_config()).workflows)["bedrock-rag"])

    assert [n.type for n in flow.nodes] == ["start", "retrieval", "llm", "end"]
    assert flow.node("search").config["properties"]["SEARCH_COUNT"] == "5"


def test_convert_embedding_keeps_operation_and_register_mode() -> None:
    """埋め込みの定義は、operation・登録方法・分割文字数を保ったまま埋め込みノードになること"""
    workflows = _by_id(convert_config(_config()).workflows)

    learn = parse_flow(workflows["kb-learn"])
    add = parse_flow(workflows["kb-learn-add"])

    assert learn.kind == WorkflowKind.LEARN
    assert learn.node("embed").config["registerMode"] == "new"
    assert learn.node("embed").config["defaultSplitLength"] == 800
    assert add.node("embed").config["registerMode"] == "add"


def test_convert_template_keeps_wildcard_service_id_and_name() -> None:
    """ひな形（* で終わるキー）は、サービス ID を末尾 * のまま、{name} を接続に残すこと"""
    workflow = _by_id(convert_config(_config()).workflows)["kb-delete-template"]
    flow = parse_flow(workflow)

    assert flow.service_ids == ("kb-delete-*",)
    assert flow.kind == WorkflowKind.DELETE
    plans = compile_flow(flow, ENVIRON, "hr")
    assert "docs_hr" in plans["embed"].properties.values()


def test_convert_replaces_plaintext_password_with_env_reference() -> None:
    """平文の VDB_PASSWORD は ${SECUAIGENT_ONPREM_DB_PASSWORD} に置き換えること"""
    workflow = _by_id(convert_config(_config()).workflows)["kb-learn"]

    properties = workflow["nodes"][1]["config"]["properties"]
    assert properties["VDB_PASSWORD"] == "${SECUAIGENT_ONPREM_DB_PASSWORD}"
    assert "secuaigent_onprem_password" not in json.dumps(workflow)


def test_convert_skips_unexpressible_and_unmapped_secrets() -> None:
    """本文だけの出力・固定の RAG Context JSON・置き換え先のない平文の秘密は、理由つきで飛ばすこと"""
    data = {
        "default": {"properties": {"VENDOR": "Echo"}},
        "services": {
            "plain": {"outputType": 2, "properties": {"VENDOR": "Echo"}},
            "fixed-rag": {"outputType": 1, "ragContextJson": "x.json"},
            "leak": {"properties": {"VENDOR": "OpenAI", "API_KEY": "sk-plain"}},
        },
    }

    result = convert_config(data, secret_env={})

    assert [w["id"] for w in result.workflows] == ["default"]
    reasons = dict(result.skipped)
    assert "outputType 2" in reasons["plain"]
    assert "ragContextJson" in reasons["fixed-rag"]
    assert "API_KEY が平文" in reasons["leak"]
    assert "sk-plain" not in json.dumps(result.skipped, ensure_ascii=False)


def test_workflow_id_normalizes_and_avoids_collisions() -> None:
    """ワークフローの ID は英小文字・数字・-・_ にし、重なれば番号を付けること"""
    taken: set[str] = set()

    assert workflow_id("Azure.Chat", taken) == "azure-chat"
    assert workflow_id("azure chat", taken) == "azure-chat-2"
    assert workflow_id("kb-learn-*", taken) == "kb-learn-template"


@pytest.mark.parametrize("directory", EXAMPLE_DIRS, ids=lambda p: p.name)
def test_example_workflows_can_be_saved(directory: Path) -> None:
    """リポジトリの例（版 3）が、そのまま保存できる（DB の検証・平文の秘密の拒否を通る）こと"""
    service = StudioService(MemoryStore(), environ=ENVIRON)

    for workflow in load_definitions(directory, {}).workflows:
        service.create(workflow)

    kinds = {item["kind"] for item in service.list_workflows()}
    assert kinds == {"chat", "learn", "sync", "delete"}


def test_main_writes_converted_files(tmp_path: Path) -> None:
    """--out を付けると、変換した版 3 の JSON をワークフローの ID の名前で書くこと"""
    config = tmp_path / "workflows.json"
    config.write_text(json.dumps(_config()), encoding="utf-8")
    out = tmp_path / "out"

    assert main([str(config), "--out", str(out)]) == 0

    names = sorted(p.name for p in out.glob("*.json"))
    assert names == [
        "bedrock-rag.json",
        "default.json",
        "kb-delete-template.json",
        "kb-learn-add.json",
        "kb-learn.json",
    ]


def test_main_posts_and_reports_conflicts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """保存は管理用 API に送り、すでにある（409）ものは失敗にせず、ほかの失敗は終了コード 1 にすること"""
    config = tmp_path / "workflows.json"
    config.write_text(json.dumps(_config()), encoding="utf-8")
    statuses = {"default": 409, "kb-learn": 400}
    sent: list[str] = []

    def fake_post(base_url: str, workflow: dict[str, Any]) -> tuple[int, str]:
        """送ったワークフローを覚え、決めた状態コードを返す。

        Parameters
        ----------
        base_url : str
            エミュレーターの URL。
        workflow : dict[str, Any]
            ワークフロー。

        Returns
        -------
        tuple[int, str]
            状態コードと本文。
        """
        sent.append(workflow["id"])
        return statuses.get(workflow["id"], 201), "{}"

    monkeypatch.setattr("scripts.import_legacy_workflows.post_workflow", fake_post)

    assert main([str(config), "--url", "http://waha.test"]) == 1

    output = capsys.readouterr().out
    assert "exist default" in output
    assert "error kb-learn" in output
    assert "saved bedrock-rag" in output
    assert len(sent) == 5


def test_convert_names_workflows_by_kind() -> None:
    """名前は、種類とサービス ID（受け皿は決まった名前）にすること"""
    names = {w["id"]: w["name"] for w in convert_config(_config()).workflows}

    assert names["default"] == "既定（受け皿 *。登録のないチャット）"
    assert names["bedrock-rag"] == "RAG チャット bedrock-rag"
    assert names["kb-learn"] == "学習 kb-learn"
    assert names["kb-delete-template"] == "削除 kb-delete-*"


def test_load_definitions_skips_non_workflow_files(tmp_path: Path) -> None:
    """ディレクトリの中の、版 3 のワークフローでない JSON は理由つきで飛ばすこと"""
    (tmp_path / "notes.json").write_text("[]", encoding="utf-8")
    (tmp_path / "chat.json").write_text(
        json.dumps({"id": "chat", "serviceIds": ["chat"]}), encoding="utf-8"
    )

    result = load_definitions(tmp_path, {})

    assert [w["id"] for w in result.workflows] == ["chat"]
    assert result.skipped[0][0] == "notes.json"


def test_main_reports_unreachable_emulator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """エミュレーターにつながらなければ、理由を出して終了コード 1 にすること"""
    config = tmp_path / "workflows.json"
    config.write_text(json.dumps(_config()), encoding="utf-8")

    def refuse(base_url: str, workflow: dict[str, Any]) -> tuple[int, str]:
        """いつもつながらない。

        Parameters
        ----------
        base_url : str
            エミュレーターの URL。
        workflow : dict[str, Any]
            ワークフロー。

        Returns
        -------
        tuple[int, str]
            返らない。

        Raises
        ------
        urllib.error.URLError
            いつも送出する。
        """
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr("scripts.import_legacy_workflows.post_workflow", refuse)

    assert main([str(config)]) == 1
    assert "につながりません" in capsys.readouterr().out


def test_legacy_import_name_resolves_to_same_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """以前の import 名と新しい名前は、差し替えも含めて同じ実体を指す。"""
    import importlib

    old_stem = Path(__file__).stem.removeprefix("test_")
    old_module = importlib.import_module(f"scripts.{old_stem}")
    new_module = importlib.import_module("scripts.import_legacy_workflows")
    assert old_module is new_module
    marker = object()
    monkeypatch.setattr(old_module, "post_workflow", marker)
    assert new_module.post_workflow is marker


def test_legacy_cli_remains_usable() -> None:
    """以前のコマンドと新しいコマンドは、同じ定義を同じ結果で検査する。"""
    import subprocess
    import sys

    old_name = Path(__file__).name.removeprefix("test_")
    scripts = REPO_ROOT / "waha-emulator" / "scripts"
    args = [str(EXAMPLE_DIRS[1]), "--dry-run"]
    old = subprocess.run(
        [sys.executable, str(scripts / old_name), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    new = subprocess.run(
        [sys.executable, str(scripts / "import_legacy_workflows.py"), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    assert old.returncode == new.returncode == 0
    assert old.stdout == new.stdout
    assert "plan" in old.stdout
