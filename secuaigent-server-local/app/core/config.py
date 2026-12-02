from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# 移植元 application.yml の spring.servlet.multipart に合わせた上限
MAX_FILE_SIZE_BYTES = 200 * 1024 * 1024
MAX_REQUEST_SIZE_BYTES = 215 * 1024 * 1024
# 登録は済んだが Waha! のセッション終了を確認できなかったときに、応答へ付けるヘッダー（移植元と同じ）
SESSION_END_STATUS_HEADER = "X-Waha-Session-End-Status"
SESSION_END_UNCONFIRMED = "unconfirmed"
# 設定値はミリ秒（移植元の *-ms）で受け取り、asyncio には秒で渡すための換算
MS_PER_SECOND = 1000
# 移植元（logging.level）のレベル名のうち、Python の logging にないものの読み替え
SPRING_LOG_LEVEL_ALIASES = {
    "TRACE": "DEBUG",
    "WARN": "WARNING",
    "FATAL": "CRITICAL",
    "OFF": "CRITICAL",
}


class DatabaseSettings(BaseSettings):
    """DB の接続先。マイグレーション（alembic）はこれだけを読む。

    Settings は認証キーなどが必須のため、マイグレーションでは DB の設定だけを読む。
    アプリと同じく環境変数と `.env` から読み、マイグレーション先とアプリの DB が
    ずれないようにする。
    """

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str = Field(
        default="sqlite+aiosqlite:///./data/nawdb.sqlite3", alias="DATABASE_URL"
    )


class Settings(DatabaseSettings):
    """移植元 application.yml の各設定を環境変数で受け取る。

    環境変数名は Spring のプロパティ名を大文字・アンダースコア区切りにしたもの
    （例: `security.server-auth-key` → `SECURITY_SERVER_AUTH_KEY`）。
    """

    # 移植元では既定値がなく未設定だと起動に失敗する。認証なしで公開される事故を
    # 防ぐため、こちらも必須にする。
    server_auth_key: str = Field(alias="SECURITY_SERVER_AUTH_KEY", min_length=1)

    waha_url: str = Field(default="http://localhost/", alias="WAHA_URL")
    waha_authkey: str = Field(default="", alias="WAHA_AUTHKEY")
    waha_result_retry_interval_ms: int = Field(
        default=2000, alias="WAHA_RESULT_RETRY_INTERVAL_MS", ge=0
    )
    waha_result_max_retries: int = Field(
        default=10, alias="WAHA_RESULT_MAX_RETRIES", ge=1
    )
    waha_retryable_deletion_services: frozenset[str] = Field(
        default_factory=frozenset, alias="WAHA_RETRYABLE_DELETION_SERVICES"
    )

    @field_validator("waha_retryable_deletion_services", mode="before")
    @classmethod
    def parse_retryable_deletion_services(cls, v: object) -> object:
        """カンマ区切りのサービスIDを重複のない集合にする。

        Parameters
        ----------
        v : object
            環境変数またはテストから渡された値。

        Returns
        -------
        object
            空白を除いたサービスIDの集合。
        """
        if isinstance(v, str):
            return frozenset(part.strip() for part in v.split(",") if part.strip())
        return v

    naw_base_url: str = Field(default="", alias="NAW_BASE_URL")

    context_path: str = Field(default="", alias="CONTEXT_PATH")

    stream_output_dir: str = Field(
        default="./data/stream-output", alias="STREAM_OUTPUT_DIR"
    )
    # Waha! が別コンテナ・ホストで動く場合、同じディレクトリが別のパスで
    # 見えるため、Waha! に渡すパスだけを置き換えられるようにする。
    stream_waha_output_dir: str | None = Field(
        default=None, alias="STREAM_WAHA_OUTPUT_DIR"
    )
    stream_tail_poll_interval_ms: int = Field(
        default=200, alias="STREAM_TAIL_POLL_INTERVAL_MS", gt=0
    )
    stream_result_poll_interval_ms: int = Field(
        default=2000, alias="STREAM_RESULT_POLL_INTERVAL_MS", gt=0
    )
    stream_emitter_timeout_ms: int = Field(
        default=600_000, alias="STREAM_EMITTER_TIMEOUT_MS", gt=0
    )
    stream_orphan_cleanup_max_age_hours: int = Field(
        default=24, alias="STREAM_ORPHAN_CLEANUP_MAX_AGE_HOURS", ge=0
    )

    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, v: str) -> str:
        """ログレベル名を Python の logging のレベル名にそろえる。

        移植元と同じレベル名（TRACE・WARN・FATAL・OFF など）で書けるようにする。
        大文字・小文字と前後の空白は問わない。

        Parameters
        ----------
        v : str
            環境変数 ``LOG_LEVEL`` の値。

        Returns
        -------
        str
            大文字にし、Python にない名前を読み替えたレベル名。
        """
        level = v.strip().upper()
        return SPRING_LOG_LEVEL_ALIASES.get(level, level)

    @field_validator("context_path")
    @classmethod
    def normalize_context_path(cls, v: str) -> str:
        """コンテキストパスを先頭 ``/`` あり・末尾 ``/`` なしの形にそろえる。

        `secuaigent/` のような指定も `/secuaigent` に揃える。ルーターの前置きに
        そのまま使うため、``/`` だけや空の指定は空文字（前置きなし）にする。

        Parameters
        ----------
        v : str
            環境変数 ``CONTEXT_PATH`` の値。

        Returns
        -------
        str
            ``/secuaigent`` の形のパス。指定がなければ空文字。
        """
        stripped = v.strip().strip("/")
        return f"/{stripped}" if stripped else ""

    @field_validator("naw_base_url")
    @classmethod
    def strip_trailing_slash(cls, v: str) -> str:
        """NAW 本体の URL から前後の空白と末尾の ``/`` を取り除く。

        移植元 NawApiClient と同じく末尾の `/` を取り除き、パスを連結したときに
        ``//`` にならないようにする。

        Parameters
        ----------
        v : str
            環境変数 ``NAW_BASE_URL`` の値。

        Returns
        -------
        str
            末尾の ``/`` を除いた URL。
        """
        return v.strip().rstrip("/")


@lru_cache
def get_settings() -> Settings:
    """環境変数と .env から設定を読み、以後は同じインスタンスを返す。

    設定はプロセスの実行中に変わらないため、``lru_cache`` で 1 回だけ読む。

    Returns
    -------
    Settings
        アプリの設定。

    Raises
    ------
    pydantic.ValidationError
        必須の設定（``SECURITY_SERVER_AUTH_KEY`` など）がない、または値が不正な場合。
    """
    return Settings()
