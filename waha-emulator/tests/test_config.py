from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.conftest import make_settings
from waha_emulator.main import create_app


def test_authkey_is_required() -> None:
    """WAHA_AUTHKEY が空ならエラーにすること"""
    with pytest.raises(ValidationError):
        make_settings(WAHA_AUTHKEY="")


def test_log_level_is_validated_and_normalized() -> None:
    """LOG_LEVEL は大文字にそろえ、logging にない名前はエラーにすること"""
    assert make_settings(LOG_LEVEL="debug").log_level == "DEBUG"
    with pytest.raises(ValidationError, match="LOG_LEVEL"):
        make_settings(LOG_LEVEL="verbose")


def test_blank_source_allowed_dir_is_unset() -> None:
    """SOURCE_ALLOWED_DIR が空文字列（compose の未設定）なら未設定になること"""
    assert make_settings(SOURCE_ALLOWED_DIR="").source_allowed_dir is None
    assert make_settings(SOURCE_ALLOWED_DIR="/mnt/fs").source_allowed_dir == Path(
        "/mnt/fs"
    )


def test_removed_settings_are_ignored() -> None:
    """消した設定（設定ファイル・JSON 保存・既定の LLM）は、渡しても使われないこと"""
    settings = make_settings(
        WAHA_WORKFLOWS_FILE="/app/config/w.json",
        WAHA_STUDIO_DIR="/data/workflows",
        LLM_PROVIDER="azure_openai",
    )

    for name in ("workflows_file", "studio_dir", "llm_provider"):
        assert not hasattr(settings, name)


def test_studio_database_url_is_unset_by_default_and_blank_is_unset() -> None:
    """DB の接続先は既定で未設定、空文字も未設定。接続先は repr に出さないこと"""
    assert make_settings().studio_database_url is None
    assert make_settings(WAHA_STUDIO_DATABASE_URL=" ").studio_database_url is None

    settings = make_settings(WAHA_STUDIO_DATABASE_URL="postgresql://u:p@db/x")

    assert settings.studio_database_url == "postgresql://u:p@db/x"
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


def test_create_app_requires_database_url() -> None:
    """保存場所も DB の接続先もなければ、起動を失敗させること（ワークフローは DB だけに置く）"""
    with pytest.raises(ValueError, match="WAHA_STUDIO_DATABASE_URL"):
        create_app(make_settings())
