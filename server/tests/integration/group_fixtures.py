"""グループの結合テストで共用する fixture。"""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.group import Group, GroupUser
from app.models.tenant import Tenant
from app.models.user import User
from tests.integration.factories import create_user


@pytest.fixture
async def other_user(session: AsyncSession, tenant: Tenant) -> User:
    """テスト用一般ユーザー（未所属想定）"""
    return await create_user(session, tenant.id, "other-test", "Other")


@pytest.fixture
async def group(session: AsyncSession, tenant: Tenant) -> Group:
    """テスト用グループ"""
    g = Group(tenant_id=tenant.id, name="Test Group")
    session.add(g)
    await session.commit()
    await session.refresh(g)
    return g


@pytest.fixture
async def group_with_admin_member(
    session: AsyncSession, tenant: Tenant, group: Group, member_user: User
) -> Group:
    """member_userをグループ内管理者として所属させたグループ"""
    gu = GroupUser(
        group_id=group.id, tenant_id=tenant.id, user_id=member_user.id, is_admin=True
    )
    session.add(gu)
    await session.commit()
    return group
