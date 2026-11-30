from collections.abc import AsyncIterator

import fakeredis.aioredis
import pytest
from fakeredis.aioredis import FakeRedis


@pytest.fixture
async def fake_redis() -> AsyncIterator[FakeRedis]:
    """fakeredis によるインメモリ Redis（テスト用）"""
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    yield redis
    await redis.flushall()
    await redis.aclose()
