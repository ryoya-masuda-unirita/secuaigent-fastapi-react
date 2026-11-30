from datetime import datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from httpx import AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker

from app.core.login_key import hash_login_key
from app.core.config import get_settings
from app.core.security import ALGORITHM, create_access_token, hash_password
from app.core.database import Base, get_session
from app.core.redis_client import get_redis_client
from app.main import app
from app.models.tenant import Tenant
from app.models.user import User
from app.models.password_history import PasswordHistory
from sqlalchemy.ext.asyncio import AsyncEngine
from collections.abc import AsyncIterator
from fakeredis.aioredis import FakeRedis
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from app.core.file_storage import FileStorage, LocalFileStorage, get_file_storage
from app.models.index import Index, IndexType
from app.models.user import UserRole
from tests.helpers import asgi_client
from tests.integration.factories import auth_headers, create_tenant, create_user

DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    """インメモリ SQLite DB エンジン"""
    _engine = create_async_engine(DATABASE_URL, echo=False)

    # SQLite はデフォルトで外部キー制約を無効にするため接続ごとに有効化する
    @event.listens_for(_engine.sync_engine, "connect")
    def set_sqlite_pragma(dbapi_conn: Any, _: Any) -> None:
        """SQLite の接続ごとに外部キー制約を有効にする。"""
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield _engine
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await _engine.dispose()


@pytest.fixture
async def session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """DB セッション"""
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)  # type: ignore[call-overload]
    async with async_session() as sess:
        yield sess

        # テスト後にテーブルをクリア
        # IntegrityError 等でセッションが中断された場合に備えてロールバックで回復する
        from sqlalchemy import text

        await sess.rollback()
        tables = [
            "system_prompt_templates",
            "feedback_learning_operation_guards",
            "local_feedback_learning_files",
            "files",
            "library_tag_mappings",
            "library_contents",
            "share_libraries",
            "libraries",
            "library_tags",
            "ai_models",
            "token_usages",
            "message_files",
            "message_feedbacks",
            "message_contents",
            "messages",
            "share_rooms",
            "shares",
            "room_pins",
            "rooms",
            "assistant_category_mappings",
            "assistant_categories",
            "assistants_endpoints",
            "indexes_endpoints",
            "indexes_groups",
            "indexes",
            "tenant_resources",
            "tenant_endpoints",
            "groups_assistants",
            "assistants",
            "groups_users",
            "groups",
            "user_import_jobs",
            "subscriptions",
            "plans",
            "password_histories",
            "users",
            "tenants",
        ]
        for table in tables:
            await sess.execute(text(f"DELETE FROM {table}"))
        await sess.commit()


@pytest.fixture
def override_get_session(session: AsyncSession) -> Iterator[None]:
    """get_session の依存性をオーバーライド"""
    app.dependency_overrides[get_session] = lambda: session
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def override_get_redis_client(fake_redis: FakeRedis) -> Iterator[None]:
    """get_redis_client の依存性をオーバーライド"""
    app.dependency_overrides[get_redis_client] = lambda: fake_redis
    yield
    app.dependency_overrides.pop(get_redis_client, None)


@pytest.fixture
def client(override_get_session: None, override_get_redis_client: None) -> AsyncClient:
    """ASGITransport を利用したテストクライアント"""
    return asgi_client(app)


@pytest.fixture
async def test_tenant(session: AsyncSession) -> Tenant:
    """テスト用テナント"""
    tenant = Tenant(
        id="test-tenant",
        name="Test Tenant",
        owner="admin",
        pw_policy_min_length=8,
        pw_policy_use_uppercase=True,
        pw_policy_use_lowercase=True,
        pw_policy_use_digits=True,
        pw_policy_use_symbols=True,
        pw_histories_limit=3,
    )
    session.add(tenant)
    await session.flush()
    await session.refresh(tenant)
    return tenant


@pytest.fixture
async def test_user(session: AsyncSession, test_tenant: Tenant) -> User:
    """テスト用ユーザー（パスワード未設定）"""
    user = User(
        id=uuid4(),
        tenant_id=test_tenant.id,
        login_id="testuser",
        name="Test User",
        role="USER",
        is_required_password_reset=False,
    )
    session.add(user)
    await session.flush()
    await session.refresh(user)
    return user


# 既存パスワード履歴の作成日を現在から何日前にするか
_EXISTING_PASSWORD_AGE_DAYS = 1


@pytest.fixture
async def test_user_with_password(
    session: AsyncSession, test_tenant: Tenant, test_user: User
) -> dict[str, Any]:
    """テスト用ユーザー（パスワード設定済み）"""
    plain_password = "TestPassword123!"
    hashed_password = hash_password(plain_password)

    password_history = PasswordHistory(
        tenant_id=test_tenant.id,
        user_id=test_user.id,
        password=hashed_password,
        # 既存の（過去に設定済みの）パスワード履歴として1日前にする。現在時刻にすると、
        # テストの SQLite では server_default の now() が秒単位になるため、同じ1秒内に
        # 再設定した履歴よりマイクロ秒付きのこちらが新しいと判定され、テストが不安定になる。
        created_at=datetime.utcnow() - timedelta(days=_EXISTING_PASSWORD_AGE_DAYS),
    )
    session.add(password_history)
    await session.flush()
    await session.refresh(password_history)

    return {
        "user": test_user,
        "plain_password": plain_password,
        "hashed_password": hashed_password,
    }


@pytest.fixture
async def test_user_with_login_key(session: AsyncSession, test_tenant: Tenant) -> User:
    """テスト用ユーザー（ログインキー設定済み）"""
    user = User(
        id=uuid4(),
        tenant_id=test_tenant.id,
        login_id="loginkeyuser",
        name="Login Key User",
        role="USER",
        login_key_hash=hash_login_key("test-login-key-1234"),
        is_required_password_reset=False,
    )
    session.add(user)
    await session.flush()
    await session.refresh(user)
    return user


@pytest.fixture
async def test_other_tenant(session: AsyncSession) -> Tenant:
    """別テナント検証用のテスト用テナント"""
    tenant = Tenant(
        id="test-other-tenant",
        name="Other Tenant",
        owner="admin",
        pw_policy_min_length=8,
        pw_policy_use_uppercase=True,
        pw_policy_use_lowercase=True,
        pw_policy_use_digits=True,
        pw_policy_use_symbols=True,
        pw_histories_limit=3,
    )
    session.add(tenant)
    await session.flush()
    await session.refresh(tenant)
    return tenant


@pytest.fixture
def valid_jwt_token(test_user: User, test_tenant: Tenant) -> str:
    """有効な JWT トークン"""
    return create_access_token(test_user.login_id, test_tenant.id)


@pytest.fixture
def expired_jwt_token(test_user: User, test_tenant: Tenant) -> str:
    """有効期限切れ JWT"""
    payload = {
        "sub": test_user.login_id,
        "tenantId": test_tenant.id,
        "exp": 1,
        "iat": 0,
    }
    return jwt.encode(payload, get_settings().secret_key, algorithm=ALGORITHM)


@pytest.fixture
def invalid_jwt_token(test_tenant: Tenant) -> str:
    """不正な JWT（異なる秘密鍵で生成）"""
    payload = {
        "sub": "testuser",
        "tenantId": test_tenant.id,
        "exp": 4102444800,
        "iat": 0,
    }
    return jwt.encode(payload, "wrong-secret-key", algorithm=ALGORITHM)


# 以下は、複数のテストファイルで同じ値だった fixture。管理者・一般ユーザー・ヘッダーは、
# テストファイルの `tenant` fixture を使う（pytest はテストから見て一番近い定義を使う）。
# 値の違うファイルは、同じ名前の fixture をそのファイルで定義して上書きする。


@pytest.fixture
async def admin_user(session: AsyncSession, tenant: Tenant) -> User:
    """テスト用テナント管理者。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    tenant : Tenant
        テストファイルの `tenant` fixture のテナント。

    Returns
    -------
    User
        ログインID `admin-test` の管理者。
    """
    return await create_user(session, tenant.id, "admin-test", "Admin", UserRole.ADMIN)


@pytest.fixture
async def member_user(session: AsyncSession, tenant: Tenant) -> User:
    """テスト用一般ユーザー。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    tenant : Tenant
        テストファイルの `tenant` fixture のテナント。

    Returns
    -------
    User
        ログインID `member-test` の一般ユーザー。
    """
    return await create_user(session, tenant.id, "member-test", "Member")


@pytest.fixture
def admin_headers(admin_user: User, tenant: Tenant) -> dict[str, str]:
    """テナント管理者のリクエストヘッダー。

    Parameters
    ----------
    admin_user : User
        テナント管理者。
    tenant : Tenant
        テストファイルの `tenant` fixture のテナント。

    Returns
    -------
    dict[str, str]
        `Authorization` と `X-Tenant-ID` を持つヘッダー。
    """
    return auth_headers(admin_user.login_id, tenant.id)


@pytest.fixture
def member_headers(member_user: User, tenant: Tenant) -> dict[str, str]:
    """一般ユーザーのリクエストヘッダー。

    Parameters
    ----------
    member_user : User
        一般ユーザー。
    tenant : Tenant
        テストファイルの `tenant` fixture のテナント。

    Returns
    -------
    dict[str, str]
        `Authorization` と `X-Tenant-ID` を持つヘッダー。
    """
    return auth_headers(member_user.login_id, tenant.id)


# ファイル API のテスト（test_files.py・test_file_vectorization_api.py）で使う fixture


@pytest.fixture
async def files_tenant(session: AsyncSession) -> Tenant:
    """ファイル API のテスト用テナント。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。

    Returns
    -------
    Tenant
        コミット済みのテナント。
    """
    return await create_tenant(session, "tenant-files-test", name="Files Test Tenant")


@pytest.fixture
async def files_admin_user(session: AsyncSession, files_tenant: Tenant) -> User:
    """ファイル API のテスト用テナント管理者。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    files_tenant : Tenant
        ファイル API のテスト用テナント。

    Returns
    -------
    User
        コミット済みの管理者。
    """
    return await create_user(
        session, files_tenant.id, "files-admin", "Files Admin", UserRole.ADMIN
    )


@pytest.fixture
def files_admin_headers(files_admin_user: User, files_tenant: Tenant) -> dict[str, str]:
    """ファイル管理者の認証ヘッダー。

    Parameters
    ----------
    files_admin_user : User
        ファイル API のテスト用テナント管理者。
    files_tenant : Tenant
        ファイル API のテスト用テナント。

    Returns
    -------
    dict[str, str]
        `Authorization` と `X-Tenant-ID` を持つヘッダー。
    """
    return auth_headers(files_admin_user.login_id, files_tenant.id)


@pytest.fixture
async def files_index(session: AsyncSession, files_tenant: Tenant) -> Index:
    """アップロード可能なSAAS_GLOBALインデックス。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    files_tenant : Tenant
        ファイル API のテスト用テナント。

    Returns
    -------
    Index
        コミット済みのインデックス。
    """
    index = Index(
        tenant_id=files_tenant.id,
        type=IndexType.SAAS_GLOBAL,
        name="Files Test Index",
    )
    session.add(index)
    await session.commit()
    await session.refresh(index)
    return index


@pytest.fixture
def file_storage_root(tmp_path: Path) -> Path:
    """テスト用ファイルストレージのルートディレクトリ。

    Parameters
    ----------
    tmp_path : Path
        pytest が用意する一時ディレクトリ。

    Returns
    -------
    Path
        一時ディレクトリの下のパス（まだ作らない）。
    """
    return tmp_path / "file-storage"


@pytest.fixture
def override_file_storage(file_storage_root: Path) -> Iterator[None]:
    """ファイルストレージをテスト用一時ディレクトリに差し替える（実ストレージへは接続しない）。

    Parameters
    ----------
    file_storage_root : Path
        テスト用ファイルストレージのルートディレクトリ。
    """

    def _get_storage() -> FileStorage:
        """テスト用ストレージを返す依存関数。

        Returns
        -------
        FileStorage
            テスト用一時ディレクトリを使うストレージ。
        """
        return LocalFileStorage(root=file_storage_root)

    app.dependency_overrides[get_file_storage] = _get_storage
    yield
    # override_get_session の後片付けが先に clear() することがあるため、無くてもよい形で外す
    app.dependency_overrides.pop(get_file_storage, None)


@pytest.fixture
def sqlite_connection() -> Iterator[sa.Connection]:
    """マイグレーションのテスト用に、トランザクションを開いた同期のインメモリ SQLite 接続。

    Yields
    ------
    Iterator[sa.Connection]
        テストの間だけ開いておく接続。
    """
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        yield conn
    engine.dispose()
