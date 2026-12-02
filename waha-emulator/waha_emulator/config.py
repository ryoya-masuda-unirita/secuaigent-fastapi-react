import logging
import re
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from waha_emulator.workflows.db_store import (
    DEFAULT_LOCK_TIMEOUT_MS,
    DEFAULT_STATEMENT_TIMEOUT_MS,
)

# server-local の SSE のタイムアウト（既定 10 分）より十分長くする
DEFAULT_SESSION_IDLE_TIMEOUT_SECONDS = 3600.0
DEFAULT_UPLOAD_MAX_FILE_BYTES = 50 * 1024 * 1024
DEFAULT_UPLOAD_MAX_SESSION_BYTES = 100 * 1024 * 1024
# ワークフローを DB に保存するときのスキーマ（onprem の DB の waha スキーマ。#645）
DEFAULT_STUDIO_DB_SCHEMA = "waha"
# スキーマ名は SQL に埋め込むため、安全な形だけを許す
DB_SCHEMA_PATTERN = re.compile(r"[a-z_][a-z0-9_]{0,62}")
RESERVED_SCHEMA_PREFIX = "pg_"


class Settings(BaseSettings):
    """エミュレーターの設定。環境変数と `.env` から読む。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    # server-local の WAHA_AUTHKEY と同じ値を設定する。認証なしで動く事故を防ぐため必須
    authkey: str = Field(alias="WAHA_AUTHKEY", min_length=1)
    # UIのリバースプロキシと管理スクリプトだけが使う。servicerunの鍵とは分ける
    admin_auth_key: SecretStr = Field(alias="WAHA_ADMIN_AUTH_KEY", repr=False)
    # server-local の同期 API・学習は execute の後に回数制限付きで結果を待つため、
    # 既定はジョブの完了まで execute を返さない（docs/issue-274/02_基本設計.md）
    execute_wait_for_completion: bool = Field(
        default=True, alias="EXECUTE_WAIT_FOR_COMPLETION"
    )
    # 設定すると、streamfilepath をこのディレクトリの中だけに制限する
    stream_allowed_dir: Path | None = Field(default=None, alias="STREAM_ALLOWED_DIR")
    # 埋め込みの学習で、execute の filepath に渡されたパスを読んでよいディレクトリ。
    # 未設定だと filepath による学習は失敗にする（任意のファイルを読ませないため）
    source_allowed_dir: Path | None = Field(default=None, alias="SOURCE_ALLOWED_DIR")
    # server-local が endsession を呼ばずに終わったセッションを破棄するまでの時間
    session_idle_timeout_seconds: float = Field(
        default=DEFAULT_SESSION_IDLE_TIMEOUT_SECONDS,
        alias="SESSION_IDLE_TIMEOUT_SECONDS",
        gt=0,
    )
    # servicerun はアップロードをセッション終了までメモリに保持するため、枯渇を防ぐ
    upload_max_file_bytes: int = Field(
        default=DEFAULT_UPLOAD_MAX_FILE_BYTES, alias="UPLOAD_MAX_FILE_BYTES", gt=0
    )
    upload_max_session_bytes: int = Field(
        default=DEFAULT_UPLOAD_MAX_SESSION_BYTES,
        alias="UPLOAD_MAX_SESSION_BYTES",
        gt=0,
    )
    workflow_db_lock_timeout_ms: int = Field(
        default=DEFAULT_LOCK_TIMEOUT_MS,
        alias="WORKFLOW_DB_LOCK_TIMEOUT_MS",
        gt=0,
    )
    workflow_db_statement_timeout_ms: int = Field(
        default=DEFAULT_STATEMENT_TIMEOUT_MS,
        alias="WORKFLOW_DB_STATEMENT_TIMEOUT_MS",
        gt=0,
    )

    @model_validator(mode="after")
    def admin_key_must_be_distinct(self) -> "Settings":
        """管理権限とservicerun権限の鍵を共用させない。"""
        if self.admin_auth_key.get_secret_value() == self.authkey:
            raise ValueError(
                "WAHA_ADMIN_AUTH_KEY は WAHA_AUTHKEY と別の値にしてください"
            )
        return self

    @field_validator("admin_auth_key")
    @classmethod
    def validate_admin_auth_key(cls, value: SecretStr) -> SecretStr:
        """管理キーの入力値を例外に出さず、必要な長さを検証する。"""
        if len(value.get_secret_value()) < 32:
            raise ValueError("WAHA_ADMIN_AUTH_KEY は32文字以上にしてください")
        return value

    @field_validator("source_allowed_dir", "studio_database_url", mode="before")
    @classmethod
    def blank_path_is_unset(cls, v: object) -> object:
        """空文字列（compose が未設定を空で渡す）は未設定として扱う。

        Parameters
        ----------
        v : object
            SOURCE_ALLOWED_DIR・WAHA_STUDIO_DATABASE_URL のいずれかの値。

        Returns
        -------
        object
            空文字列なら None、それ以外は受け取った値。
        """
        return None if isinstance(v, str) and not v.strip() else v

    # ワークフロー（画面で組んだもの）の保存先。ワークフローは DB だけに置く（#652・#653）。
    # 未設定なら起動を失敗させる（テストは保存場所の偽物を渡す）
    studio_database_url: str | None = Field(
        default=None, alias="WAHA_STUDIO_DATABASE_URL", repr=False
    )
    studio_db_schema: str = Field(
        default=DEFAULT_STUDIO_DB_SCHEMA, alias="WAHA_STUDIO_DB_SCHEMA"
    )

    @field_validator("studio_db_schema")
    @classmethod
    def validate_studio_db_schema(cls, v: str) -> str:
        """スキーマ名が SQL に埋め込んでよい形かを、起動時に確かめる。

        Parameters
        ----------
        v : str
            WAHA_STUDIO_DB_SCHEMA の値。

        Returns
        -------
        str
            前後の空白を除いたスキーマ名。

        Raises
        ------
        ValueError
            英小文字・数字・`_` 以外を含むとき、PostgreSQL が予約する `pg_` で始まるとき。
        """
        schema = v.strip()
        if DB_SCHEMA_PATTERN.fullmatch(schema) is None or schema.startswith(
            RESERVED_SCHEMA_PREFIX
        ):
            raise ValueError(f"WAHA_STUDIO_DB_SCHEMA が不正です: {v}")
        return schema

    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        """logging にないレベル名は、起動時に分かりやすいメッセージで失敗させる。

        Parameters
        ----------
        v : str
            LOG_LEVEL の値。

        Returns
        -------
        str
            大文字にしたレベル名。

        Raises
        ------
        ValueError
            logging にないレベル名のとき。
        """
        level = v.strip().upper()
        if level not in logging.getLevelNamesMapping():
            raise ValueError(f"LOG_LEVEL が不正です: {v}")
        return level


@lru_cache
def get_settings() -> Settings:
    """環境変数・.env から設定を読む（認証キーは必須）。

    Returns
    -------
    Settings
        設定。
    """
    return Settings()
