import pytest
from httpx import AsyncClient

from app.models.assistant import Assistant, AssistantType
from app.models.group import Group, GroupUser
from app.models.room import Room
from app.models.share import Share, ShareRoom
from app.models.tenant import Tenant
from app.models.user import User
from sqlalchemy.ext.asyncio import AsyncSession
from tests.integration.factories import (
    auth_headers,
    build_user,
    create_tenant,
    create_user,
)


@pytest.fixture
async def shares_tenant(session: AsyncSession) -> Tenant:
    """テスト用テナント"""
    return await create_tenant(session, "tenant-shares-test")


@pytest.fixture
async def other_tenant(session: AsyncSession) -> Tenant:
    """別テナント（テナント分離の確認用）"""
    return await create_tenant(session, "tenant-shares-other")


@pytest.fixture
async def room_owner_user(session: AsyncSession, shares_tenant: Tenant) -> User:
    """ルームの所有者ユーザー"""
    return await create_user(session, shares_tenant.id, "share-owner", "Room Owner")


@pytest.fixture
async def group_member_user(session: AsyncSession, shares_tenant: Tenant) -> User:
    """グループに所属するユーザー"""
    return await create_user(
        session, shares_tenant.id, "share-group-member", "Group Member"
    )


@pytest.fixture
async def unrelated_user(session: AsyncSession, shares_tenant: Tenant) -> User:
    """共有に無関係なユーザー"""
    return await create_user(
        session, shares_tenant.id, "share-unrelated", "Unrelated User"
    )


@pytest.fixture
async def share_assistant(session: AsyncSession, shares_tenant: Tenant) -> Assistant:
    """共有対象ルームのアシスタント"""
    assistant = Assistant(
        tenant_id=shares_tenant.id,
        type=AssistantType.SAAS_CHAT,
        name="Share Assistant",
        include_history=False,
    )
    session.add(assistant)
    await session.commit()
    await session.refresh(assistant)
    return assistant


@pytest.fixture
async def owned_room(
    session: AsyncSession,
    shares_tenant: Tenant,
    room_owner_user: User,
    share_assistant: Assistant,
) -> Room:
    """ユーザー自身のルーム"""
    room = Room(
        tenant_id=shares_tenant.id,
        name="Owner Room",
        default_assistant_id=share_assistant.id,
        user_id=room_owner_user.id,
    )
    session.add(room)
    await session.commit()
    await session.refresh(room)
    return room


@pytest.fixture
async def target_group(
    session: AsyncSession, shares_tenant: Tenant, group_member_user: User
) -> Group:
    """共有先のグループ"""
    group = Group(tenant_id=shares_tenant.id, name="Target Group")
    session.add(group)
    await session.commit()
    await session.refresh(group)
    session.add(
        GroupUser(
            group_id=group.id,
            tenant_id=shares_tenant.id,
            user_id=group_member_user.id,
            is_admin=False,
        )
    )
    await session.commit()
    return group


@pytest.fixture
async def owned_share(
    session: AsyncSession, shares_tenant: Tenant, owned_room: Room, target_group: Group
) -> Share:
    """共有済みのルームと共有先グループ"""
    share = Share(tenant_id=shares_tenant.id, room_id=owned_room.id)
    session.add(share)
    await session.commit()
    await session.refresh(share)
    session.add(
        ShareRoom(
            tenant_id=shares_tenant.id,
            share_id=share.id,
            room_id=owned_room.id,
            group_id=target_group.id,
        )
    )
    await session.commit()
    return share


@pytest.fixture
def owner_headers(room_owner_user: User, shares_tenant: Tenant) -> dict[str, str]:
    """ルーム所有者の認証ヘッダー"""
    return auth_headers(room_owner_user.login_id, shares_tenant.id)


@pytest.fixture
def group_member_headers(
    group_member_user: User, shares_tenant: Tenant
) -> dict[str, str]:
    """グループ所属ユーザーの認証ヘッダー"""
    return auth_headers(group_member_user.login_id, shares_tenant.id)


@pytest.fixture
def unrelated_user_headers(
    unrelated_user: User, shares_tenant: Tenant
) -> dict[str, str]:
    """無関係なユーザーの認証ヘッダー"""
    return auth_headers(unrelated_user.login_id, shares_tenant.id)


class TestShareRouter:
    """共有 API のテスト"""

    class TestUpsertShare:
        """共有の作成・更新のテスト"""

        async def test_create_share_with_owned_room_and_valid_group(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_room: Room,
            target_group: Group,
        ) -> None:
            """自分が所有するルームに実在するグループを指定して共有リンクを作成できること"""
            async with client as c:
                response = await c.post(
                    "/api/shares",
                    json={"roomId": owned_room.id, "teamIds": [target_group.id]},
                    headers=owner_headers,
                )

            assert response.status_code == 200
            body = response.json()["data"]
            assert body["roomId"] == owned_room.id
            assert body["teamIds"] == [target_group.id]

        async def test_create_share_with_invalid_group_id_returns_400(
            self, client: AsyncClient, owner_headers: dict[str, str], owned_room: Room
        ) -> None:
            """存在しないグループIDを指定すると400エラーになること"""
            async with client as c:
                response = await c.post(
                    "/api/shares",
                    json={"roomId": owned_room.id, "teamIds": ["nonexistent-group"]},
                    headers=owner_headers,
                )

            assert response.status_code == 400

        async def test_create_share_with_empty_team_ids_returns_400(
            self, client: AsyncClient, owner_headers: dict[str, str], owned_room: Room
        ) -> None:
            """teamIdsが空だとバリデーションエラーになること"""
            async with client as c:
                response = await c.post(
                    "/api/shares",
                    json={"roomId": owned_room.id, "teamIds": []},
                    headers=owner_headers,
                )

            assert response.status_code == 400

        async def test_upsert_share_replaces_groups_without_creating_new_share(
            self,
            client: AsyncClient,
            session: AsyncSession,
            shares_tenant: Tenant,
            owner_headers: dict[str, str],
            owned_room: Room,
            target_group: Group,
        ) -> None:
            """既存の共有リンクに再度POSTすると同一IDのまま共有先グループが入れ替わること"""
            other_group = Group(tenant_id=shares_tenant.id, name="Other Group")
            session.add(other_group)
            await session.commit()
            await session.refresh(other_group)

            async with client as c:
                first = await c.post(
                    "/api/shares",
                    json={"roomId": owned_room.id, "teamIds": [target_group.id]},
                    headers=owner_headers,
                )
                second = await c.post(
                    "/api/shares",
                    json={"roomId": owned_room.id, "teamIds": [other_group.id]},
                    headers=owner_headers,
                )

            assert first.json()["data"]["id"] == second.json()["data"]["id"]
            assert second.json()["data"]["teamIds"] == [other_group.id]

        async def test_create_share_with_other_users_room_returns_403(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            target_group: Group,
            session: AsyncSession,
            shares_tenant: Tenant,
            unrelated_user: User,
            share_assistant: Assistant,
        ) -> None:
            """他人が所有するルームを指定するとエラーになること"""
            other_room = Room(
                tenant_id=shares_tenant.id,
                name="Unrelated Room",
                default_assistant_id=share_assistant.id,
                user_id=unrelated_user.id,
            )
            session.add(other_room)
            await session.commit()
            await session.refresh(other_room)

            async with client as c:
                response = await c.post(
                    "/api/shares",
                    json={"roomId": other_room.id, "teamIds": [target_group.id]},
                    headers=owner_headers,
                )

            assert response.status_code == 403

    class TestResolveShareAccess:
        """共有アクセス解決のテスト"""

        async def test_resolve_access_as_owner_returns_not_read_only(
            self,
            client: AsyncClient,
            owner_headers: dict[str, str],
            owned_share: Share,
            owned_room: Room,
        ) -> None:
            """所有者本人はisReadOnly=falseで解決できること"""
            async with client as c:
                response = await c.get(
                    f"/api/shares/{owned_share.id}/access", headers=owner_headers
                )

            assert response.status_code == 200
            body = response.json()["data"]
            assert body["roomId"] == owned_room.id
            assert body["isReadOnly"] is False

        async def test_resolve_access_as_shared_group_member_returns_read_only(
            self,
            client: AsyncClient,
            group_member_headers: dict[str, str],
            owned_share: Share,
        ) -> None:
            """共有先グループのメンバーはisReadOnly=trueで解決できること"""
            async with client as c:
                response = await c.get(
                    f"/api/shares/{owned_share.id}/access", headers=group_member_headers
                )

            assert response.status_code == 200
            assert response.json()["data"]["isReadOnly"] is True

        async def test_resolve_access_as_unrelated_user_returns_403(
            self,
            client: AsyncClient,
            unrelated_user_headers: dict[str, str],
            owned_share: Share,
        ) -> None:
            """共有先グループに属さないユーザーはエラーになること"""
            async with client as c:
                response = await c.get(
                    f"/api/shares/{owned_share.id}/access",
                    headers=unrelated_user_headers,
                )

            assert response.status_code == 403

        async def test_resolve_access_with_nonexistent_share_id_returns_404(
            self, client: AsyncClient, owner_headers: dict[str, str]
        ) -> None:
            """存在しない共有リンクIDを指定すると404になること"""
            async with client as c:
                response = await c.get(
                    "/api/shares/nonexistent/access", headers=owner_headers
                )

            assert response.status_code == 404

    class TestDeleteShare:
        """共有削除のテスト"""

        async def test_delete_share_as_owner_succeeds(
            self, client: AsyncClient, owner_headers: dict[str, str], owned_share: Share
        ) -> None:
            """所有者本人が削除でき、以後のアクセス解決が404になること"""
            async with client as c:
                delete_response = await c.delete(
                    f"/api/shares/{owned_share.id}", headers=owner_headers
                )
                access_response = await c.get(
                    f"/api/shares/{owned_share.id}/access", headers=owner_headers
                )

            assert delete_response.status_code == 200
            assert delete_response.json() == {"data": {"id": owned_share.id}}
            assert access_response.status_code == 404

        async def test_delete_share_as_non_owner_returns_403(
            self,
            client: AsyncClient,
            group_member_headers: dict[str, str],
            owned_share: Share,
        ) -> None:
            """所有者でないユーザーが削除しようとするとエラーになること"""
            async with client as c:
                response = await c.delete(
                    f"/api/shares/{owned_share.id}", headers=group_member_headers
                )

            assert response.status_code == 403

        async def test_delete_nonexistent_share_returns_404(
            self, client: AsyncClient, owner_headers: dict[str, str]
        ) -> None:
            """存在しない共有リンクIDを指定すると404になること"""
            async with client as c:
                response = await c.delete(
                    "/api/shares/nonexistent", headers=owner_headers
                )

            assert response.status_code == 404

    class TestTenantIsolation:
        """テナント分離のテスト"""

        async def test_resolve_access_on_other_tenant_share_returns_404(
            self,
            client: AsyncClient,
            session: AsyncSession,
            other_tenant: Tenant,
            owner_headers: dict[str, str],
        ) -> None:
            """別テナントの共有リンクIDを指定した操作が404になること"""
            other_tenant_user = build_user(
                other_tenant.id, "other-tenant-owner", "Other Tenant Owner"
            )
            session.add(other_tenant_user)
            await session.commit()
            await session.refresh(other_tenant_user)

            other_tenant_assistant = Assistant(
                tenant_id=other_tenant.id,
                type=AssistantType.SAAS_CHAT,
                name="Other Tenant Assistant",
                include_history=False,
            )
            session.add(other_tenant_assistant)
            await session.commit()
            await session.refresh(other_tenant_assistant)

            other_tenant_room = Room(
                tenant_id=other_tenant.id,
                name="Other Tenant Room",
                default_assistant_id=other_tenant_assistant.id,
                user_id=other_tenant_user.id,
            )
            session.add(other_tenant_room)
            await session.commit()
            await session.refresh(other_tenant_room)

            other_tenant_share = Share(
                tenant_id=other_tenant.id, room_id=other_tenant_room.id
            )
            session.add(other_tenant_share)
            await session.commit()
            await session.refresh(other_tenant_share)

            async with client as c:
                response = await c.get(
                    f"/api/shares/{other_tenant_share.id}/access", headers=owner_headers
                )

            assert response.status_code == 404
