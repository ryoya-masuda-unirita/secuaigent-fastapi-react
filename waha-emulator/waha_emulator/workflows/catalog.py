"""ノードのプロパティ名の候補（画面が、入れられる名前を選ばせるために使う）。"""

import os
from collections.abc import Mapping
from typing import Any

from embedding_adapter.constants import PropertyIds as EmbeddingPropertyIds
from generative_ai_adapter.constants import PropertyIds
from generative_ai_core.property_ids import EMBEDDING_VENDOR_NAMES, VDB_VENDOR_NAMES
from generative_ai_core.provider.model import CoreProviderId
from retrieval_adapter.constants import RetrievalPropertyIds

from waha_emulator.workflows.properties import (
    EMBEDDING_RESERVED,
    GENERATIVE_AI_RESERVED,
    RETRIEVAL_RESERVED,
)
from waha_emulator.workflows.secrets import is_secret_name

# 画面の「環境変数から選ぶ」に出す名前の末尾。接続の設定に使いそうなものだけに絞る
# （エミュレーターの内部の設定（WAHA_* の URL など）や、ベースイメージの GPG_KEY まで並べないため）
# _TOKEN・_SECRET は、接続に使わない認証情報（AWS_SESSION_TOKEN など）まで並ぶため入れない
ENV_VAR_SUFFIXES = (
    "_API_KEY",
    "_PASSWORD",
    "_ENDPOINT",
    "_DEPLOYMENT",
)

# 学習・削除の行に付けるテナント ID の既定（onprem の例と同じ）
DEFAULT_TENANT_ID = "tenant-default"
# Echo は外部に送らないため、URL・キー・モデル名は決まったダミーを隠して入れる
_ECHO_FIXED = {"URL": "http://echo.invalid", "API_KEY": "echo", "MODEL_NAME": "echo"}


def _field(
    name: str,
    label: str,
    *,
    default: str = "",
    placeholder: str = "",
) -> dict[str, Any]:
    """VENDOR ごとに出す欄の定義を作る。

    Parameters
    ----------
    name : str
        プロパティの名前。
    label : str
        画面に出す名前。
    default : str
        VENDOR を選んだときに入れる値。
    placeholder : str
        入力の例。

    Returns
    -------
    dict[str, Any]
        `{"name", "label", "default", "placeholder", "secret"}`。
    """
    return {
        "name": name,
        "label": label,
        "default": default,
        "placeholder": placeholder,
        "secret": is_secret_name(name),
    }


def _vendor(
    name: str,
    label: str,
    fields: list[dict[str, Any]],
    fixed: Mapping[str, str] | None = None,
    *,
    vendor_id: str,
) -> dict[str, Any]:
    """VENDOR の候補 1 つを作る。

    Parameters
    ----------
    name : str
        VENDOR に書く名前（アダプターが受け付ける名前）。
    label : str
        画面に出す名前。
    fields : list[dict[str, Any]]
        この VENDOR で出す欄。
    fixed : Mapping[str, str] | None
        欄を出さずに入れる値。
    vendor_id : str
        VENDOR の ID（定義に `1` のような ID で書かれたものを、画面が名前と同じに扱うため）。

    Returns
    -------
    dict[str, Any]
        `{"name", "id", "label", "fields", "fixed"}`。
    """
    return {
        "name": name,
        "id": vendor_id,
        "label": label,
        "fields": fields,
        "fixed": dict(fixed or {}),
    }


def _provider_id(name: str) -> str:
    """生成AI のプロバイダ名から、ベンダー ID（文字列）を引く。

    Parameters
    ----------
    name : str
        プロバイダの正式名。

    Returns
    -------
    str
        ベンダー ID。
    """
    return str(CoreProviderId.parse(name).vendor_id)


def _table_id(table: Mapping[str, str], name: str) -> str:
    """ID → 名前の表から、名前の ID を引く。

    Parameters
    ----------
    table : Mapping[str, str]
        ID → 名前の表（埋め込み・ベクトル DB の VENDOR）。
    name : str
        名前。

    Returns
    -------
    str
        ID。
    """
    return next(key for key, value in table.items() if value == name)


def _llm_fields(url: str, model: str, key_env: str) -> list[dict[str, Any]]:
    """生成AI・埋め込みで共通の 3 つの欄（URL・API キー・モデル名）を作る。

    Parameters
    ----------
    url : str
        URL の既定値。
    model : str
        モデル名の既定値（空なら入力の例だけ）。
    key_env : str
        API キーの既定の環境変数の名前。

    Returns
    -------
    list[dict[str, Any]]
        URL・API_KEY・MODEL_NAME の欄。
    """
    return [
        _field("URL", "URL", default=url, placeholder="https://..."),
        _field("API_KEY", "API キー", default=f"${{{key_env}}}"),
        _field(
            "MODEL_NAME", "モデル名", default=model, placeholder="モデル名・デプロイ名"
        ),
    ]


def _generative_vendors() -> list[dict[str, Any]]:
    """生成AI ノードの VENDOR の候補を返す。

    アダプターが実行できるプロバイダ（`generative_ai_adapter.vendor.RUNNABLE_PROVIDERS`）だけにする。
    Anthropic・GoogleAIStudio は保存時の検証は通るが、実行で「未対応」になるため出さない。

    Returns
    -------
    list[dict[str, Any]]
        OpenAI・AzureOpenAI・Bedrock・Echo。
    """
    return [
        _vendor(
            "OpenAI",
            "OpenAI",
            _llm_fields("https://api.openai.com/v1", "gpt-4.1-mini", "OPENAI_API_KEY"),
            vendor_id=_provider_id("OpenAI"),
        ),
        _vendor(
            "AzureOpenAI",
            "Azure OpenAI",
            _llm_fields(
                "${AZURE_OPENAI_ENDPOINT}",
                "${AZURE_OPENAI_DEPLOYMENT}",
                "AZURE_OPENAI_API_KEY",
            ),
            vendor_id=_provider_id("AzureOpenAI"),
        ),
        _vendor(
            "Bedrock",
            "AWS Bedrock（Claude）",
            _llm_fields(
                "https://bedrock-mantle.ap-northeast-1.api.aws/anthropic",
                "anthropic.claude-haiku-4-5",
                "BEDROCK_API_KEY",
            ),
            vendor_id=_provider_id("Bedrock"),
        ),
        _vendor(
            "Echo",
            "Echo（確認用。質問をそのまま返す）",
            [],
            _ECHO_FIXED,
            vendor_id=_provider_id("Echo"),
        ),
    ]


def _embedding_vendors() -> list[dict[str, Any]]:
    """検索・埋め込みノードの埋め込み（VENDOR）の候補を返す。

    Returns
    -------
    list[dict[str, Any]]
        OpenAI・AzureOpenAI・Bedrock・SecuAiGent・Echo。どれも欄にテナント ID を持つ。
    """
    vendors = [
        _vendor(
            "OpenAI",
            "OpenAI",
            _llm_fields(
                "https://api.openai.com/v1", "text-embedding-3-small", "OPENAI_API_KEY"
            ),
            vendor_id=_table_id(EMBEDDING_VENDOR_NAMES, "OpenAI"),
        ),
        _vendor(
            "AzureOpenAI",
            "Azure OpenAI",
            _llm_fields(
                "${AZURE_OPENAI_ENDPOINT}",
                "${AZURE_OPENAI_EMBEDDING_DEPLOYMENT}",
                "AZURE_OPENAI_API_KEY",
            ),
            vendor_id=_table_id(EMBEDDING_VENDOR_NAMES, "AzureOpenAI"),
        ),
        _vendor(
            "Bedrock",
            # Titan V2 は次元数（1536）が合わないため、V1 を既定にする（onprem/README.md）
            "AWS Bedrock（Titan）",
            _llm_fields(
                "https://bedrock-runtime.ap-northeast-1.amazonaws.com",
                "amazon.titan-embed-text-v1",
                "BEDROCK_API_KEY",
            ),
            vendor_id=_table_id(EMBEDDING_VENDOR_NAMES, "Bedrock"),
        ),
        _vendor(
            "SecuAiGent",
            "SecuAiGent",
            _llm_fields("https://...", "", "SECUAIGENT_API_KEY"),
            vendor_id=_table_id(EMBEDDING_VENDOR_NAMES, "SecuAiGent"),
        ),
        _vendor(
            "Echo",
            "Echo（確認用。キー不要）",
            [],
            _ECHO_FIXED,
            vendor_id=_table_id(EMBEDDING_VENDOR_NAMES, "Echo"),
        ),
    ]
    # テナント ID は、どの VENDOR でも学習した行に付き、削除（GraphRAG の片付け）で必須になる。
    # VENDOR を替えても外れないよう、すべての VENDOR の欄に入れる
    for vendor in vendors:
        vendor["fields"].append(
            _field("TENANT_ID", "テナント ID", default=DEFAULT_TENANT_ID)
        )
    return vendors


def _vector_db_vendors() -> list[dict[str, Any]]:
    """検索ノードのベクトル DB（VDB_VENDOR）の候補を返す。

    Returns
    -------
    list[dict[str, Any]]
        `PostgreSQL(PGVector)`・`Azure AI Search`。
    """
    return [
        _vendor(
            "PostgreSQL(PGVector)",
            "PostgreSQL（pgvector）",
            [
                _field("VDB_URL", "ホスト:ポート", default="secuaigent-onprem-db:5432"),
                _field("VDB_USER_NAME", "ユーザー名", default="secuaigent_onprem"),
                _field(
                    "VDB_PASSWORD",
                    "パスワード",
                    default="${SECUAIGENT_ONPREM_DB_PASSWORD}",
                ),
                _field(
                    "VDB_DATABASE_NAME", "データベース名", default="secuaigent_onprem"
                ),
                _field("VDB_TABLE_NAME", "テーブル名", default="docs"),
            ],
            vendor_id=_table_id(VDB_VENDOR_NAMES, "PostgreSQL(PGVector)"),
        ),
        _vendor(
            "Azure AI Search",
            "Azure AI Search",
            [
                _field(
                    "VDB_URL", "URL", placeholder="https://<name>.search.windows.net"
                ),
                _field("VDB_API_KEY", "API キー", default="${AZURE_SEARCH_API_KEY}"),
                _field("VDB_INDEX_NAME", "インデックス名"),
            ],
            vendor_id=_table_id(VDB_VENDOR_NAMES, "Azure AI Search"),
        ),
    ]


def _entries(names: dict[str, int], reserved: frozenset[str]) -> list[dict[str, Any]]:
    """プロパティ名の一覧を、画面向けの形にする。

    エミュレーターがジョブごとに決める名前は、書けないため入れない。

    Parameters
    ----------
    names : dict[str, int]
        アダプターのプロパティの名前 → ID。
    reserved : frozenset[str]
        書けない名前。

    Returns
    -------
    list[dict[str, Any]]
        名前順の `{"name": 名前, "secret": 秘密情報か}`。
    """
    return [
        {"name": name, "secret": is_secret_name(name)}
        for name in sorted(names)
        if name not in reserved
    ]


def env_var_names(environ: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """接続の設定に使えそうな環境変数の名前と、値があるかを返す（値そのものは返さない）。

    Parameters
    ----------
    environ : Mapping[str, str] | None
        調べる環境変数。None ならこのプロセスの環境変数。

    Returns
    -------
    list[dict[str, Any]]
        名前順の `{"name": 名前, "set": 値が空でないか}`。
    """
    source = os.environ if environ is None else environ
    return [
        {"name": name, "set": bool(source[name])}
        for name in sorted(source)
        if name.upper().endswith(ENV_VAR_SUFFIXES)
    ]


def property_catalog() -> dict[str, Any]:
    """生成AI・検索・埋め込みのノードに書けるプロパティ名・VENDOR・環境変数の候補を返す。

    Returns
    -------
    dict[str, Any]
        `generativeAi`・`retrieval`・`embedding`（プロパティ名）、`vendors`（VENDOR ごとの欄。
        埋め込みのノードは、検索と同じ `embedding`・`vectorDb` を使う）、`envVars`
        （環境変数の名前）。
    """
    return {
        "generativeAi": _entries(PropertyIds.by_name(), GENERATIVE_AI_RESERVED),
        "retrieval": _entries(RetrievalPropertyIds.by_name(), RETRIEVAL_RESERVED),
        "embedding": _entries(EmbeddingPropertyIds.by_name(), EMBEDDING_RESERVED),
        "vendors": {
            "generativeAi": _generative_vendors(),
            "embedding": _embedding_vendors(),
            "vectorDb": _vector_db_vendors(),
        },
        "envVars": env_var_names(),
    }
