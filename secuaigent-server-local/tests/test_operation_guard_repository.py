"""削除操作ガードの再試行権を検証する。"""

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories import operation_guard_repository


async def test_only_one_concurrent_claim_succeeds(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """同じ再試行権を並行取得しても成功する要求は1つだけであること。"""
    async with session_factory() as setup_session:
        assert await operation_guard_repository.begin(
            setup_session, "tenant", operation_guard_repository.KIND_DELETE, "file"
        )
        await operation_guard_repository.mark_deletion_retryable(
            setup_session, "tenant", "file", "target"
        )

    async def claim() -> bool:
        async with session_factory() as session:
            return await operation_guard_repository.claim_deletion_retry(
                session, "tenant", "file", "target"
            )

    results = await asyncio.gather(claim(), claim())

    assert sorted(results) == [False, True]


async def test_different_target_cannot_claim(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """記録した削除対象と異なる要求には再試行権を渡さないこと。"""
    async with session_factory() as session:
        assert await operation_guard_repository.begin(
            session, "tenant", operation_guard_repository.KIND_DELETE, "file"
        )
        await operation_guard_repository.mark_deletion_retryable(
            session, "tenant", "file", "target"
        )

        assert not await operation_guard_repository.claim_deletion_retry(
            session, "tenant", "file", "different"
        )
