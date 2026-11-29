from datetime import datetime, timedelta
from uuid import uuid4

import fakeredis.aioredis
import jwt
import pytest
from httpx import ASGITransport, AsyncClient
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
import asyncio
from typing import Any

DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(scope="session")
def event_loop() -> Iterator[asyncio.AbstractEventLoop]:
    """Session-scoped event loop for async tests"""
    import asyncio

    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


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
async def fake_redis() -> AsyncIterator[FakeRedis]:
    """fakeredis によるインメモリ Redis（テスト用）"""
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    yield redis
    await redis.flushall()
    await redis.aclose()


@pytest.fixture
def override_get_redis_client(fake_redis: FakeRedis) -> Iterator[None]:
    """get_redis_client の依存性をオーバーライド"""
    app.dependency_overrides[get_redis_client] = lambda: fake_redis
    yield
    app.dependency_overrides.pop(get_redis_client, None)


@pytest.fixture
def client(override_get_session: None, override_get_redis_client: None) -> AsyncClient:
    """ASGITransport を利用したテストクライアント"""
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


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
