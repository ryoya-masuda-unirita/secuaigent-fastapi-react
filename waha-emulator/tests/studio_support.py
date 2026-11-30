"""ノードと線で組んだワークフローのテストで使う定義の作成。"""

import os
from typing import Any

# Echo（キー不要の確認用）の接続。core のプロバイダ設定は URL・キー・モデル名を必須に
# するため、使われない値を入れておく
ECHO_PROPERTIES = {
    "VENDOR": "Echo",
    "URL": "http://echo.invalid",
    "API_KEY": "echo",
    "MODEL_NAME": "echo",
}

# DB には平文の秘密を保存しないため、テストのベクトル DB のパスワードも環境変数で渡す
VDB_PASSWORD_ENV = "WAHA_TEST_VDB_PASSWORD"
os.environ.setdefault(VDB_PASSWORD_ENV, "password")

RETRIEVAL_PROPERTIES = {
    **ECHO_PROPERTIES,
    "VDB_VENDOR": "PostgreSQL(PGVector)",
    "VDB_URL": "db.invalid:5432",
    "VDB_USER_NAME": "user",
    "VDB_PASSWORD": f"${{{VDB_PASSWORD_ENV}}}",
    "VDB_DATABASE_NAME": "appdb",
    "VDB_TABLE_NAME": "vectors",
    "SEARCH_COUNT": "2",
}


def flow_data(
    flow_id: str = "polish",
    *,
    service_ids: list[str] | None = None,
    properties: dict[str, str] | None = None,
    retrieval: bool = False,
) -> dict[str, Any]:
    """版 3 の、推敲のワークフロー（開始 →（検索 →）下書き → 推敲 → 終了）の定義を作る。

    Parameters
    ----------
    flow_id : str
        ワークフローの ID。
    service_ids : list[str] | None
        サービス ID。None なら ID と同じ名前 1 つ。
    properties : dict[str, str] | None
        生成AI ノードの接続のプロパティ。None なら echo。
    retrieval : bool
        True なら、開始と下書きの間に検索ノード（ID は `ret`）を入れる。

    Returns
    -------
    dict[str, Any]
        保存の形（JSON の値）の定義。
    """
    connection = dict(properties or ECHO_PROPERTIES)
    data: dict[str, Any] = {
        "version": 3,
        "id": flow_id,
        "name": f"推敲 {flow_id}",
        "serviceIds": service_ids or [flow_id],
        "nodes": [
            {"id": "start", "type": "start", "position": {"x": 0, "y": 0}},
            {
                "id": "draft",
                "type": "llm",
                "name": "下書き",
                "position": {"x": 280, "y": 0},
                "config": {
                    "instruction": "次の質問に回答してください",
                    "properties": dict(connection),
                },
            },
            {
                "id": "polish",
                "type": "llm",
                "name": "推敲",
                "position": {"x": 560, "y": 0},
                "config": {
                    "instruction": "次の下書きの誤りを直してください",
                    "properties": dict(connection),
                },
            },
            {
                "id": "end",
                "type": "end",
                "name": "終了",
                "position": {"x": 840, "y": 0},
            },
        ],
        "edges": [
            {"source": "start", "target": "draft"},
            {"source": "draft", "target": "polish"},
            {"source": "polish", "target": "end"},
        ],
    }
    if retrieval:
        data["nodes"].insert(
            1,
            {
                "id": "ret",
                "type": "retrieval",
                "name": "検索",
                "position": {"x": 140, "y": 0},
                "config": {"properties": dict(RETRIEVAL_PROPERTIES)},
            },
        )
        data["edges"][0] = {"source": "start", "target": "ret"}
        data["edges"].insert(1, {"source": "ret", "target": "draft"})
    return data


def rag_check_flow_data(
    flow_id: str = "rag-check", *, service_ids: list[str] | None = None
) -> dict[str, Any]:
    """版 3 の、根拠チェック付きの RAG（検索 → 回答 → 判定 → 条件分岐 → 2 つの終了）の定義を作る。

    Parameters
    ----------
    flow_id : str
        ワークフローの ID。
    service_ids : list[str] | None
        サービス ID。None なら ID と同じ名前 1 つ。

    Returns
    -------
    dict[str, Any]
        保存の形（JSON の値）の定義。
    """
    return {
        "version": 3,
        "id": flow_id,
        "name": f"根拠チェック {flow_id}",
        "serviceIds": service_ids or [flow_id],
        "nodes": [
            {"id": "start", "type": "start"},
            {
                "id": "ret",
                "type": "retrieval",
                "name": "検索",
                "config": {"properties": dict(RETRIEVAL_PROPERTIES)},
            },
            {
                "id": "answer",
                "type": "llm",
                "name": "回答",
                "config": {"properties": dict(ECHO_PROPERTIES)},
            },
            {
                "id": "judge",
                "type": "llm",
                "name": "判定",
                "config": {
                    "instruction": (
                        "前のノードの回答が、資料に書いてあれば OK、"
                        "なければ NG とだけ答えてください"
                    ),
                    "properties": dict(ECHO_PROPERTIES),
                },
            },
            {
                "id": "check",
                "type": "branch",
                "name": "判定は OK か",
                "config": {"operator": "contains", "value": "OK"},
            },
            {
                "id": "end-ok",
                "type": "end",
                "name": "回答する",
                "config": {"source": "answer"},
            },
            {
                "id": "end-ng",
                "type": "end",
                "name": "回答できない",
                "config": {"fixedText": "根拠となる文書が見つからず、お答えできません"},
            },
        ],
        "edges": [
            {"source": "start", "target": "ret"},
            {"source": "ret", "target": "answer"},
            {"source": "answer", "target": "judge"},
            {"source": "judge", "target": "check"},
            {"source": "check", "target": "end-ok", "sourceHandle": "true"},
            {"source": "check", "target": "end-ng", "sourceHandle": "false"},
        ],
    }


def chat_flow_data(
    flow_id: str = "chat",
    *,
    service_ids: list[str] | None = None,
    properties: dict[str, str] | None = None,
    name: str | None = None,
) -> dict[str, Any]:
    """普通のチャット（開始 → 生成AI → 終了）の定義を作る。

    生成AI は、会話履歴・添付ファイルも渡す（設定ファイルの定義で動いていたときと同じ）。

    Parameters
    ----------
    flow_id : str
        ワークフローの ID。
    service_ids : list[str] | None
        サービス ID。None なら ID と同じ名前 1 つ。
    properties : dict[str, str] | None
        生成AI ノードの接続のプロパティ。None なら echo。
    name : str | None
        名前。None なら `チャット <ID>`。

    Returns
    -------
    dict[str, Any]
        保存の形（JSON の値）の定義。
    """
    return {
        "version": 3,
        "id": flow_id,
        "name": name or f"チャット {flow_id}",
        "serviceIds": service_ids or [flow_id],
        "nodes": [
            {"id": "start", "type": "start", "position": {"x": 0, "y": 0}},
            {
                "id": "answer",
                "type": "llm",
                "name": "回答",
                "position": {"x": 280, "y": 0},
                "config": {
                    "properties": dict(properties or ECHO_PROPERTIES),
                    "includeHistory": True,
                    "includeAttachment": True,
                },
            },
            {"id": "end", "type": "end", "position": {"x": 560, "y": 0}},
        ],
        "edges": [
            {"source": "start", "target": "answer"},
            {"source": "answer", "target": "end"},
        ],
    }


def catch_all_echo_flow() -> dict[str, Any]:
    """登録のないチャットを受ける、Echo の受け皿（サービス ID `*`）の定義を作る。

    Returns
    -------
    dict[str, Any]
        保存の形（JSON の値）の定義。
    """
    return chat_flow_data("default", service_ids=["*"], name="既定（Echo）")


def embedding_flow_data(
    flow_id: str,
    operation: str,
    *,
    service_ids: list[str] | None = None,
    properties: dict[str, str] | None = None,
    **config: Any,
) -> dict[str, Any]:
    """学習・削除・同期（開始 → 埋め込み → 終了）の定義を作る。

    Parameters
    ----------
    flow_id : str
        ワークフローの ID。
    operation : str
        `learn`・`delete`・`sync`。
    service_ids : list[str] | None
        サービス ID。None なら ID と同じ名前 1 つ。
    properties : dict[str, str] | None
        埋め込みノードの接続のプロパティ。None なら echo とテスト用のベクトル DB。
    **config : Any
        埋め込みノードの `config` に足す項目（`registerMode`・`defaultSplitLength`）。

    Returns
    -------
    dict[str, Any]
        保存の形（JSON の値）の定義。
    """
    connection = dict(
        properties
        or {
            **{k: v for k, v in RETRIEVAL_PROPERTIES.items() if k != "SEARCH_COUNT"},
            "TENANT_ID": "tenant-a",
        }
    )
    return {
        "version": 3,
        "id": flow_id,
        "name": f"埋め込み {flow_id}",
        "serviceIds": service_ids or [flow_id],
        "nodes": [
            {"id": "start", "type": "start", "position": {"x": 0, "y": 0}},
            {
                "id": "embed",
                "type": "embedding",
                "name": "埋め込み",
                "position": {"x": 280, "y": 0},
                "config": {"operation": operation, "properties": connection, **config},
            },
            {"id": "end", "type": "end", "position": {"x": 560, "y": 0}},
        ],
        "edges": [
            {"source": "start", "target": "embed"},
            {"source": "embed", "target": "end"},
        ],
    }
