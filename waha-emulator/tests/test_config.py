from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.conftest import make_settings
from waha_emulator.config import (
    DEFAULT_UPLOAD_MAX_FILE_BYTES,
    DEFAULT_UPLOAD_MAX_SESSION_BYTES,
    Settings,
)
from waha_emulator.main import create_app
from waha_emulator.workflows.db_store import (
    DEFAULT_LOCK_TIMEOUT_MS,
    DEFAULT_STATEMENT_TIMEOUT_MS,
)


def test_authkey_is_required() -> None:
    """WAHA_AUTHKEY が空ならエラーにすること"""
    with pytest.raises(ValidationError):
        make_settings(WAHA_AUTHKEY="")


def test_admin_auth_key_is_required_strong_and_hidden_from_repr() -> None:
    """管理キーは必須かつ32文字以上で、reprに露出しないこと"""
    with pytest.raises(ValidationError, match="WAHA_ADMIN_AUTH_KEY"):
        Settings(_env_file=None, WAHA_AUTHKEY="waha-key")
    short_secret = "short-secret-" + "x" * 18
    with pytest.raises(ValidationError, match="WAHA_ADMIN_AUTH_KEY") as error:
        make_settings(WAHA_ADMIN_AUTH_KEY=short_secret)
    assert short_secret not in str(error.value)

    secret = "s" * 32
    settings = make_settings(WAHA_ADMIN_AUTH_KEY=secret)
    assert settings.admin_auth_key.get_secret_value() == secret
    assert secret not in repr(settings)

    with pytest.raises(ValidationError, match="WAHA_AUTHKEY と別"):
        make_settings(WAHA_AUTHKEY=secret, WAHA_ADMIN_AUTH_KEY=secret)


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


def test_upload_limits_have_safe_defaults_and_must_be_positive() -> None:
    """アップロード上限は安全な既定値を持ち、0以下を拒否すること"""
    settings = make_settings()
    assert settings.upload_max_file_bytes == DEFAULT_UPLOAD_MAX_FILE_BYTES
    assert settings.upload_max_session_bytes == DEFAULT_UPLOAD_MAX_SESSION_BYTES

    with pytest.raises(ValidationError, match="UPLOAD_MAX_FILE_BYTES"):
        make_settings(UPLOAD_MAX_FILE_BYTES=0)
    with pytest.raises(ValidationError, match="UPLOAD_MAX_SESSION_BYTES"):
        make_settings(UPLOAD_MAX_SESSION_BYTES=-1)


def test_workflow_db_timeouts_have_defaults_and_must_be_positive() -> None:
    """DBタイムアウトは安全な既定値を持ち、0以下を拒否すること"""
    settings = make_settings()
    assert settings.workflow_db_lock_timeout_ms == DEFAULT_LOCK_TIMEOUT_MS
    assert settings.workflow_db_statement_timeout_ms == DEFAULT_STATEMENT_TIMEOUT_MS

    with pytest.raises(ValidationError, match="WORKFLOW_DB_LOCK_TIMEOUT_MS"):
        make_settings(WORKFLOW_DB_LOCK_TIMEOUT_MS=0)
    with pytest.raises(ValidationError, match="WORKFLOW_DB_STATEMENT_TIMEOUT_MS"):
        make_settings(WORKFLOW_DB_STATEMENT_TIMEOUT_MS=-1)
