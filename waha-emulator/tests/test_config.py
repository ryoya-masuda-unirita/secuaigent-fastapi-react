from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.conftest import make_settings


def test_azure_openai_requires_endpoint_key_and_deployment() -> None:
    """azure_openai で接続先が足りなければ、足りない環境変数名を示してエラーにすること"""
    with pytest.raises(ValidationError) as exc_info:
        make_settings(
            LLM_PROVIDER="azure_openai",
            AZURE_OPENAI_ENDPOINT="https://example.openai.azure.com",
        )

    message = str(exc_info.value)
    assert "AZURE_OPENAI_API_KEY" in message
    assert "AZURE_OPENAI_DEPLOYMENT" in message
    assert "AZURE_OPENAI_ENDPOINT," not in message


def test_authkey_is_required() -> None:
    """WAHA_AUTHKEY が空ならエラーにすること"""
    with pytest.raises(ValidationError):
        make_settings(WAHA_AUTHKEY="")


def test_log_level_is_validated_and_normalized() -> None:
    """LOG_LEVEL は大文字にそろえ、logging にない名前はエラーにすること"""
    assert make_settings(LOG_LEVEL="debug").log_level == "DEBUG"
    with pytest.raises(ValidationError, match="LOG_LEVEL"):
        make_settings(LOG_LEVEL="verbose")


def test_unknown_provider_is_rejected() -> None:
    """未知の LLM_PROVIDER はエラーにすること"""
    with pytest.raises(ValidationError):
        make_settings(LLM_PROVIDER="unknown")


def test_blank_path_is_unset() -> None:
    """WAHA_WORKFLOWS_FILE が空文字列（compose の未設定）なら未設定になること"""
    assert make_settings(WAHA_WORKFLOWS_FILE="").workflows_file is None
    assert make_settings(WAHA_WORKFLOWS_FILE="/app/config/w.json").workflows_file == (
        Path("/app/config/w.json")
    )


def test_studio_dir_is_unset_by_default_and_blank_is_unset() -> None:
    """ワークフローの保存先は、未設定・空文字列のとき None（管理用 API を載せない）であること"""
    assert make_settings().studio_dir is None
    assert make_settings(WAHA_STUDIO_DIR="").studio_dir is None
    assert make_settings(WAHA_STUDIO_DIR="/data/workflows").studio_dir == Path(
        "/data/workflows"
    )


def test_studio_database_url_is_unset_by_default_and_blank_is_unset() -> None:
    """DB の接続先は既定で未設定、空文字も未設定。どちらかの保存先で管理用 API が有効になること"""
    assert make_settings().studio_database_url is None
    assert make_settings(WAHA_STUDIO_DATABASE_URL=" ").studio_database_url is None
    assert not make_settings().studio_enabled

    settings = make_settings(WAHA_STUDIO_DATABASE_URL="postgresql://u:p@db/x")

    assert settings.studio_enabled
    assert settings.studio_db_schema == "waha"
    assert "u:p" not in repr(settings)


def test_studio_db_schema_rejects_unsafe_name() -> None:
    """スキーマ名に SQL に使えない文字があれば、起動時にエラーにすること"""
    assert make_settings(WAHA_STUDIO_DB_SCHEMA=" waha_test ").studio_db_schema == (
        "waha_test"
    )
    with pytest.raises(ValidationError, match="WAHA_STUDIO_DB_SCHEMA"):
        make_settings(WAHA_STUDIO_DB_SCHEMA='waha"; DROP SCHEMA public; --')
    with pytest.raises(ValidationError, match="WAHA_STUDIO_DB_SCHEMA"):
        make_settings(WAHA_STUDIO_DB_SCHEMA="pg_waha")
