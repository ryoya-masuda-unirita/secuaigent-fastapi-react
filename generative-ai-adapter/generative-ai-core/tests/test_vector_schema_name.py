"""ベクトルのテーブルを置くスキーマ名（環境変数 VECTOR_DB_SCHEMA）のテスト（#645）。"""

import pytest
from generative_ai_core.retrieval.pgroonga_gateway import index_usage_sql, search_sql
from generative_ai_core.vector.schema import qualified_table_name
from generative_ai_core.vector.target import vector_schema


def test_vector_schema_defaults_to_public() -> None:
    """環境変数がなければ、移植元どおり public になること"""
    assert vector_schema({}) == "public"


def test_vector_schema_blank_falls_back_to_public() -> None:
    """空白だけのときも public になること"""
    assert vector_schema({"VECTOR_DB_SCHEMA": "  "}) == "public"


def test_vector_schema_reads_env_and_lowercases() -> None:
    """環境変数の値を小文字にして使うこと"""
    assert vector_schema({"VECTOR_DB_SCHEMA": " Vector "}) == "vector"


def test_vector_schema_rejects_unsafe_identifier() -> None:
    """SQL に埋め込めない名前は ValueError にすること"""
    with pytest.raises(ValueError, match="VECTOR_DB_SCHEMA"):
        vector_schema({"VECTOR_DB_SCHEMA": "vector; drop table x"})


def test_generated_sql_uses_public_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """既定では、テーブル作成・PGroonga 検索の SQL が public のテーブルを指すこと"""
    monkeypatch.delenv("VECTOR_DB_SCHEMA", raising=False)

    assert qualified_table_name("docs") == "public.docs"
    assert "from public.docs where" in search_sql("docs")
    assert "select id from public.docs " in index_usage_sql("docs")


def test_generated_sql_uses_configured_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    """VECTOR_DB_SCHEMA=vector のとき、テーブル作成・PGroonga 検索の SQL が vector を指すこと"""
    monkeypatch.setenv("VECTOR_DB_SCHEMA", "vector")

    assert qualified_table_name("docs") == "vector.docs"
    assert "from vector.docs where" in search_sql("docs")
    assert "select id from vector.docs " in index_usage_sql("docs")
