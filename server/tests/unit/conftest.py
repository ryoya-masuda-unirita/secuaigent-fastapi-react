import pytest
from uuid import uuid4

import fakeredis.aioredis

from app.core.security import hash_password
from app.models.tenant import Tenant
from app.models.user import User, UserRole
from collections.abc import AsyncIterator
from fakeredis.aioredis import FakeRedis
from typing import Any


@pytest.fixture
def test_tenant() -> Tenant:
    """テスト用テナント（DB なし）"""
    return Tenant(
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


@pytest.fixture
def test_user(test_tenant: Tenant) -> User:
    """テスト用ユーザー（DB なし）"""
    return User(
        id=uuid4(),
        tenant_id=test_tenant.id,
        login_id="testuser",
        name="Test User",
        role=UserRole.USER,
        is_required_password_reset=False,
    )


@pytest.fixture
def test_user_with_password(test_tenant: Tenant, test_user: User) -> dict[str, Any]:
    """テスト用ユーザー（パスワード設定済み、DB なし）"""
    plain_password = "TestPassword123!"
    hashed_password = hash_password(plain_password)

    return {
        "user": test_user,
        "plain_password": plain_password,
        "hashed_password": hashed_password,
    }


@pytest.fixture
async def fake_redis() -> AsyncIterator[FakeRedis]:
    """fakeredis によるインメモリ Redis（テスト用）"""
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    yield redis
    await redis.flushall()
    await redis.aclose()
