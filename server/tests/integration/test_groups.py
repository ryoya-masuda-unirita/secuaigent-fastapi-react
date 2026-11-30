from datetime import datetime, timezone
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.security import create_access_token
from app.main import app
from app.models.assistant import (
    Assistant,
    AssistantCategoryMapping,
    AssistantType,
    GroupAssistant,
)
from app.models.assistant_category import AssistantCategory
from app.models.group import Group, GroupUser
from app.models.plan import Plan
from app.models.prompt_template import GroupPromptTemplate, PromptTemplate
from app.models.subscription import Subscription, SubscriptionStatus
from app.models.tenant import Tenant
from app.models.token_usage import TokenUsage
from app.models.user import User, UserRole
from sqlalchemy.ext.asyncio import AsyncSession
from uuid import UUID


@pytest.fixture
async def tenant(session: AsyncSession) -> Tenant:
    """テスト用テナント"""
    t = Tenant(
        id="tenant-groups-test",
        name="Groups Test Tenant",
        owner="admin",
        pw_policy_min_length=8,
        pw_policy_use_uppercase=True,
        pw_policy_use_lowercase=True,
        pw_policy_use_digits=True,
        pw_policy_use_symbols=True,
        pw_policy_valid_symbols="!@#$",
        pw_validity_period_days=90,
        pw_histories_limit=3,
    )
    session.add(t)
    await session.commit()
    await session.refresh(t)
    return t


@pytest.fixture
async def admin_user(session: AsyncSession, tenant: Tenant) -> User:
    """テスト用テナント管理者"""
    u = User(
        id=uuid4(),
        tenant_id=tenant.id,
        login_id="admin-test",
        name="Admin",
        role=UserRole.ADMIN,
        is_required_password_reset=False,
    )
    session.add(u)
    await session.commit()
    await session.refresh(u)
    return u


@pytest.fixture
async def member_user(session: AsyncSession, tenant: Tenant) -> User:
    """テスト用一般ユーザー（グループ所属想定）"""
    u = User(
        id=uuid4(),
        tenant_id=tenant.id,
        login_id="member-test",
        name="Member",
        role=UserRole.USER,
        is_required_password_reset=False,
    )
    session.add(u)
    await session.commit()
    await session.refresh(u)
    return u


@pytest.fixture
async def other_user(session: AsyncSession, tenant: Tenant) -> User:
    """テスト用一般ユーザー（未所属想定）"""
    u = User(
        id=uuid4(),
        tenant_id=tenant.id,
        login_id="other-test",
        name="Other",
        role=UserRole.USER,
        is_required_password_reset=False,
    )
    session.add(u)
    await session.commit()
    await session.refresh(u)
    return u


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


def _headers(login_id: str, tenant_id: str) -> dict[str, str]:
    """ユーザーの認証ヘッダーを作る。

    Parameters
    ----------
    login_id : str
        ログインID。
    tenant_id : str
        テナントID。

    Returns
    -------
    dict[str, str]
        Authorization と X-Tenant-ID のヘッダー。
    """
    token = create_access_token(login_id, tenant_id)
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": tenant_id}


@pytest.fixture
def admin_headers(admin_user: User, tenant: Tenant) -> dict[str, str]:
    """テナント管理者の認証ヘッダー"""
    return _headers(admin_user.login_id, tenant.id)


@pytest.fixture
def member_headers(member_user: User, tenant: Tenant) -> dict[str, str]:
    """グループメンバーの認証ヘッダー"""
    return _headers(member_user.login_id, tenant.id)


@pytest.fixture
def other_headers(other_user: User, tenant: Tenant) -> dict[str, str]:
    """グループ外ユーザーの認証ヘッダー"""
    return _headers(other_user.login_id, tenant.id)


@pytest.fixture
def client(override_get_session: None) -> AsyncClient:
    """テスト用の HTTP クライアント"""
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


class TestGetGroups:
    """GET /api/groups"""

    async def test_returns_all_groups_when_not_belonged(
        self, client: AsyncClient, admin_headers: dict[str, str], group: Group
    ) -> None:
        """isBelonged未指定の場合テナント内の全グループが返ること"""
        async with client as c:
            response = await c.get("/api/groups", headers=admin_headers)

        assert response.status_code == 200
        ids = [g["id"] for g in response.json()]
        assert group.id in ids

    async def test_returns_only_belonging_groups(
        self,
        client: AsyncClient,
        member_headers: dict[str, str],
        group_with_admin_member: Group,
        tenant: Tenant,
        session: AsyncSession,
    ) -> None:
        """isBelonged=trueの場合、所属するグループのみ返ること"""
        other_group = Group(tenant_id=tenant.id, name="Not Belonging")
        session.add(other_group)
        await session.commit()

        async with client as c:
            response = await c.get(
                "/api/groups", params={"isBelonged": "true"}, headers=member_headers
            )

        assert response.status_code == 200
        ids = [g["id"] for g in response.json()]
        assert group_with_admin_member.id in ids
        assert other_group.id not in ids

    async def test_returns_assistants_and_prompt_templates(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_assistant: Group,
        assistant: Assistant,
        group_with_prompt_template: Group,
        prompt_template: PromptTemplate,
    ) -> None:
        """紐づくアシスタント・プロンプトテンプレートの実データがレスポンスに含まれること"""
        async with client as c:
            response = await c.get("/api/groups", headers=admin_headers)

        assert response.status_code == 200
        body = next(g for g in response.json() if g["id"] == group_with_assistant.id)
        assert body["assistantIds"] == [assistant.id]
        assert body["assistants"] == [assistant.name]
        assert body["promptTemplateIds"] == [prompt_template.id]
        assert body["promptTemplates"] == [prompt_template.name]

    async def test_returns_empty_lists_when_nothing_linked(
        self, client: AsyncClient, admin_headers: dict[str, str], group: Group
    ) -> None:
        """アシスタント・プロンプトテンプレートが紐づいていない場合は空リストのままであること"""
        async with client as c:
            response = await c.get("/api/groups", headers=admin_headers)

        assert response.status_code == 200
        body = next(g for g in response.json() if g["id"] == group.id)
        assert body["assistantIds"] == []
        assert body["assistants"] == []
        assert body["promptTemplateIds"] == []
        assert body["promptTemplates"] == []

    async def test_multiple_groups_do_not_mix_assistant_data(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        group: Group,
        assistant: Assistant,
        other_assistant: Assistant,
    ) -> None:
        """複数グループを一覧取得したとき、紐付けデータが他グループと混在しないこと"""
        other_group = Group(tenant_id=tenant.id, name="Other Group")
        session.add(other_group)
        await session.commit()
        await session.refresh(other_group)

        session.add(
            GroupAssistant(
                group_id=group.id, tenant_id=tenant.id, assistant_id=assistant.id
            )
        )
        session.add(
            GroupAssistant(
                group_id=other_group.id,
                tenant_id=tenant.id,
                assistant_id=other_assistant.id,
            )
        )
        await session.commit()

        async with client as c:
            response = await c.get("/api/groups", headers=admin_headers)

        assert response.status_code == 200
        body_by_id = {g["id"]: g for g in response.json()}
        assert body_by_id[group.id]["assistantIds"] == [assistant.id]
        assert body_by_id[other_group.id]["assistantIds"] == [other_assistant.id]


class TestListAdminGroups:
    """GET /api/admin/groups"""

    async def test_tenant_admin_sees_all_groups(
        self, client: AsyncClient, admin_headers: dict[str, str], group: Group
    ) -> None:
        """テナント管理者は全グループを取得できること"""
        async with client as c:
            response = await c.get("/api/admin/groups", headers=admin_headers)

        assert response.status_code == 200
        body = response.json()
        assert "data" in body and "total" in body and "page" in body and "size" in body
        assert any(g["id"] == group.id for g in body["data"])

    async def test_group_admin_sees_only_managed_groups(
        self,
        client: AsyncClient,
        member_headers: dict[str, str],
        group_with_admin_member: Group,
        tenant: Tenant,
        session: AsyncSession,
    ) -> None:
        """グループ管理者は自分が管理するグループのみ取得できること"""
        other_group = Group(tenant_id=tenant.id, name="Not Managed")
        session.add(other_group)
        await session.commit()

        async with client as c:
            response = await c.get("/api/admin/groups", headers=member_headers)

        assert response.status_code == 200
        ids = [g["id"] for g in response.json()["data"]]
        assert group_with_admin_member.id in ids
        assert other_group.id not in ids

    async def test_non_group_admin_sees_no_groups(
        self, client: AsyncClient, other_headers: dict[str, str], group: Group
    ) -> None:
        """いずれのグループも管理していない一般ユーザーは0件になること（403にはならない）"""
        async with client as c:
            response = await c.get("/api/admin/groups", headers=other_headers)

        assert response.status_code == 200
        assert response.json()["data"] == []


class TestAllGroups:
    """GET /api/admin/all-groups"""

    async def test_tenant_admin_can_access(
        self, client: AsyncClient, admin_headers: dict[str, str], group: Group
    ) -> None:
        """テナント管理者は全グループ一覧を取得できること"""
        async with client as c:
            response = await c.get("/api/admin/all-groups", headers=admin_headers)

        assert response.status_code == 200

    async def test_group_admin_gets_403(
        self,
        client: AsyncClient,
        member_headers: dict[str, str],
        group_with_admin_member: Group,
    ) -> None:
        """グループ管理者（テナント管理者でない）は403になること"""
        async with client as c:
            response = await c.get("/api/admin/all-groups", headers=member_headers)

        assert response.status_code == 403


class TestGroupCrud:
    """POST/GET/PATCH/DELETE /api/admin/groups/{id}"""

    async def test_tenant_admin_creates_group(
        self, client: AsyncClient, admin_headers: dict[str, str]
    ) -> None:
        """テナント管理者はグループを作成できること"""
        async with client as c:
            response = await c.post(
                "/api/admin/groups", json={"name": "New Group"}, headers=admin_headers
            )

        assert response.status_code == 200
        assert response.json()["name"] == "New Group"

    async def test_group_admin_cannot_create_group(
        self, client: AsyncClient, member_headers: dict[str, str]
    ) -> None:
        """グループ管理者はグループを作成できないこと"""
        async with client as c:
            response = await c.post(
                "/api/admin/groups", json={"name": "New Group"}, headers=member_headers
            )

        assert response.status_code == 403

    async def test_get_nonexistent_group_returns_404(
        self, client: AsyncClient, admin_headers: dict[str, str]
    ) -> None:
        """存在しないグループの取得は404になること"""
        async with client as c:
            response = await c.get(
                "/api/admin/groups/nonexistent", headers=admin_headers
            )

        assert response.status_code == 404

    async def test_group_admin_updates_own_group(
        self,
        client: AsyncClient,
        member_headers: dict[str, str],
        group_with_admin_member: Group,
    ) -> None:
        """グループ管理者は自分の管理グループを更新できること"""
        async with client as c:
            response = await c.patch(
                f"/api/admin/groups/{group_with_admin_member.id}",
                json={"name": "Renamed"},
                headers=member_headers,
            )

        assert response.status_code == 200
        assert response.json()["name"] == "Renamed"

    async def test_unrelated_user_cannot_update_group(
        self, client: AsyncClient, other_headers: dict[str, str], group: Group
    ) -> None:
        """無関係な一般ユーザーはグループを更新できないこと"""
        async with client as c:
            response = await c.patch(
                f"/api/admin/groups/{group.id}",
                json={"name": "Renamed"},
                headers=other_headers,
            )

        assert response.status_code == 403

    async def test_tenant_admin_deletes_group(
        self, client: AsyncClient, admin_headers: dict[str, str], group: Group
    ) -> None:
        """テナント管理者はグループを削除できること"""
        async with client as c:
            response = await c.delete(
                f"/api/admin/groups/{group.id}", headers=admin_headers
            )

        assert response.status_code == 204

    async def test_group_admin_cannot_delete_group(
        self,
        client: AsyncClient,
        member_headers: dict[str, str],
        group_with_admin_member: Group,
    ) -> None:
        """グループ管理者はグループを削除できないこと"""
        async with client as c:
            response = await c.delete(
                f"/api/admin/groups/{group_with_admin_member.id}",
                headers=member_headers,
            )

        assert response.status_code == 403


class TestGroupUsers:
    """GET/POST/DELETE/PATCH /api/admin/groups/{groupId}/users"""

    async def test_get_group_users_returns_spring_page_shape(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_admin_member: Group,
    ) -> None:
        """所属ユーザー一覧がcontent/totalElements/number/size形式で返ること"""
        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group_with_admin_member.id}/users",
                headers=admin_headers,
            )

        assert response.status_code == 200
        body = response.json()
        assert {"content", "totalElements", "number", "size"}.issubset(body.keys())
        assert len(body["content"]) == 1
        assert body["content"][0]["groupAdmin"] is True

    async def test_get_group_users_does_not_return_login_key(
        self,
        client: AsyncClient,
        session: AsyncSession,
        admin_headers: dict[str, str],
        group_with_admin_member: Group,
        member_user: User,
    ) -> None:
        """所属ユーザー一覧はログインキーを返さないこと（Issue #309、移植元 NAW-1342）"""
        member_user.login_key_hash = "member-secret-hash"
        session.add(member_user)
        await session.commit()

        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group_with_admin_member.id}/users",
                headers=admin_headers,
            )

        assert response.status_code == 200
        row = response.json()["content"][0]
        assert "loginKey" not in row
        assert "hasLoginKey" not in row
        assert "member-secret-key" not in response.text

    async def test_add_user_to_group(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group: Group,
        other_user: User,
    ) -> None:
        """ユーザーをグループに追加できること"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group.id}/users",
                json={"userIds": [str(other_user.id)]},
                headers=admin_headers,
            )

        assert response.status_code == 204

    async def test_add_already_member_is_idempotent(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_admin_member: Group,
        member_user: User,
    ) -> None:
        """既に所属済みのユーザーを追加してもエラーにならないこと"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group_with_admin_member.id}/users",
                json={"userIds": [str(member_user.id)]},
                headers=admin_headers,
            )

        assert response.status_code == 204

    async def test_add_nonexistent_user_returns_404(
        self, client: AsyncClient, admin_headers: dict[str, str], group: Group
    ) -> None:
        """存在しないユーザーIDの追加は404になること"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group.id}/users",
                json={"userIds": [str(uuid4())]},
                headers=admin_headers,
            )

        assert response.status_code == 404

    async def test_add_malformed_user_id_returns_404(
        self, client: AsyncClient, admin_headers: dict[str, str], group: Group
    ) -> None:
        """UUID形式でないユーザーIDの追加は404になること（500にならない）"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group.id}/users",
                json={"userIds": ["not-a-uuid"]},
                headers=admin_headers,
            )

        assert response.status_code == 404

    async def test_remove_malformed_user_id_returns_404(
        self, client: AsyncClient, admin_headers: dict[str, str], group: Group
    ) -> None:
        """UUID形式でないユーザーIDの削除は404になること（500にならない）"""
        async with client as c:
            response = await c.delete(
                f"/api/admin/groups/{group.id}/users/not-a-uuid", headers=admin_headers
            )

        assert response.status_code == 404

    async def test_update_role_malformed_user_id_returns_404(
        self, client: AsyncClient, admin_headers: dict[str, str], group: Group
    ) -> None:
        """UUID形式でないユーザーIDのロール更新は404になること（500にならない）"""
        async with client as c:
            response = await c.patch(
                f"/api/admin/groups/{group.id}/users/not-a-uuid",
                json={"groupAdmin": True},
                headers=admin_headers,
            )

        assert response.status_code == 404

    async def test_search_with_percent_is_treated_as_literal(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_admin_member: Group,
        member_user: User,
    ) -> None:
        """検索文字列の%が特殊文字として展開されずリテラル扱いされること"""
        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group_with_admin_member.id}/users",
                params={"searchText": "%"},
                headers=admin_headers,
            )

        assert response.status_code == 200
        assert response.json()["totalElements"] == 0

    async def test_remove_user_from_group(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_admin_member: Group,
        member_user: User,
    ) -> None:
        """ユーザーをグループから削除できること"""
        async with client as c:
            response = await c.delete(
                f"/api/admin/groups/{group_with_admin_member.id}/users/{member_user.id}",
                headers=admin_headers,
            )

        assert response.status_code == 204

    async def test_remove_non_member_is_idempotent(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group: Group,
        other_user: User,
    ) -> None:
        """既に非所属のユーザーを削除してもエラーにならないこと"""
        async with client as c:
            response = await c.delete(
                f"/api/admin/groups/{group.id}/users/{other_user.id}",
                headers=admin_headers,
            )

        assert response.status_code == 204

    async def test_update_group_user_role(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_admin_member: Group,
        member_user: User,
    ) -> None:
        """グループ内管理者フラグを更新できること"""
        async with client as c:
            response = await c.patch(
                f"/api/admin/groups/{group_with_admin_member.id}/users/{member_user.id}",
                json={"groupAdmin": False},
                headers=admin_headers,
            )

        assert response.status_code == 204

    async def test_group_admin_cannot_remove_self(
        self,
        client: AsyncClient,
        member_headers: dict[str, str],
        group_with_admin_member: Group,
        member_user: User,
    ) -> None:
        """グループ管理者は自分自身をグループから削除できないこと"""
        async with client as c:
            response = await c.delete(
                f"/api/admin/groups/{group_with_admin_member.id}/users/{member_user.id}",
                headers=member_headers,
            )

        assert response.status_code == 403

    async def test_group_admin_cannot_change_own_role(
        self,
        client: AsyncClient,
        member_headers: dict[str, str],
        group_with_admin_member: Group,
        member_user: User,
    ) -> None:
        """グループ管理者は自分自身のロールを変更できないこと"""
        async with client as c:
            response = await c.patch(
                f"/api/admin/groups/{group_with_admin_member.id}/users/{member_user.id}",
                json={"groupAdmin": False},
                headers=member_headers,
            )

        assert response.status_code == 403

    async def test_tenant_admin_can_remove_self_from_group(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        admin_user: User,
        tenant: Tenant,
        session: AsyncSession,
        group: Group,
    ) -> None:
        """テナント管理者は自分自身をグループから削除できること（自己操作禁止の対象外）"""
        gu = GroupUser(
            group_id=group.id, tenant_id=tenant.id, user_id=admin_user.id, is_admin=True
        )
        session.add(gu)
        await session.commit()

        async with client as c:
            response = await c.delete(
                f"/api/admin/groups/{group.id}/users/{admin_user.id}",
                headers=admin_headers,
            )

        assert response.status_code == 204


@pytest.fixture
async def usage_plan(session: AsyncSession) -> Plan:
    """テスト用プラン（NAW-1172: includeUsage検証用）"""
    plan = Plan(
        id="plan-groups-usage-test",
        name="Standard",
        max_users=10,
        max_credits_per_month=1000,
    )
    session.add(plan)
    await session.commit()
    await session.refresh(plan)
    return plan


async def _create_active_subscription(
    session: AsyncSession, tenant_id: str, plan_id: str
) -> None:
    """本日（UTC）を契約開始日とする有効なサブスクリプションを作成する。

    請求期間解決ロジックはUTCの日付で判定するため、契約開始日もUTCの日付で作る
    （ローカル日付で作るとUTCと日付が異なる時間帯に有効な契約として扱われない）。
    """
    session.add(
        Subscription(
            tenant_id=tenant_id,
            plan_id=plan_id,
            status=SubscriptionStatus.ACTIVE,
            start_date=datetime.now(timezone.utc).date(),
            end_date=None,
        )
    )
    await session.commit()


def _token_usage(tenant_id: str, user_id: UUID, input_credits: int = 0) -> TokenUsage:
    """テスト用のトークン使用量を作る。

    Parameters
    ----------
    tenant_id : str
        テナントID。
    user_id : UUID
        使用したユーザーのID。
    input_credits : int
        入力のクレジット。

    Returns
    -------
    TokenUsage
        テスト用のトークン使用量。
    """
    return TokenUsage(
        tenant_id=tenant_id,
        user_id=user_id,
        model="gpt-4",
        input_tokens=100,
        output_tokens=100,
        input_credits=input_credits,
        created_at=datetime.now(timezone.utc),
    )


async def _add_members(
    session: AsyncSession,
    tenant_id: str,
    group_id: str,
    names: list[str],
    updated_at: datetime | None = None,
) -> None:
    """指定した表示名のユーザーを作成してグループに所属させる。"""
    for i, name in enumerate(names):
        user = User(
            id=uuid4(),
            tenant_id=tenant_id,
            login_id=f"sort-member-{i}",
            name=name,
            role=UserRole.USER,
            is_required_password_reset=False,
        )
        session.add(user)
        await session.flush()
        member = GroupUser(
            group_id=group_id, tenant_id=tenant_id, user_id=user.id, is_admin=False
        )
        if updated_at is not None:
            member.updated_at = updated_at
        session.add(member)
    await session.commit()


async def _get_member_ids(
    c: AsyncClient, group_id: str, headers: dict, sort: str
) -> list[str]:
    """フロントエンドと同じクエリで所属ユーザー一覧を取得し、userIdの並びを返す。"""
    response = await c.get(
        f"/api/admin/groups/{group_id}/users",
        headers=headers,
        params={"sort": sort, "includeUsage": "true", "searchText": ""},
    )
    assert response.status_code == 200
    return [u["userId"] for u in response.json()["content"]]


class TestGroupUsersSort:
    """GET /api/admin/groups/{groupId}/users の並べ替え（Issue #181）"""

    async def test_sort_by_name_switches_first_row_by_direction(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        group: Group,
    ) -> None:
        """ユーザー表示名順の昇順・降順で先頭行が入れ替わり、並びが完全に反転すること"""
        await _add_members(session, tenant.id, group.id, ["carol", "Bob", "alice"])

        async with client as c:
            asc_res = await c.get(
                f"/api/admin/groups/{group.id}/users",
                headers=admin_headers,
                params={"sort": "name,asc", "includeUsage": "true"},
            )
            desc_res = await c.get(
                f"/api/admin/groups/{group.id}/users",
                headers=admin_headers,
                params={"sort": "name,desc", "includeUsage": "true"},
            )

        assert asc_res.status_code == 200
        assert desc_res.status_code == 200
        asc_names = [u["name"] for u in asc_res.json()["content"]]
        desc_names = [u["name"] for u in desc_res.json()["content"]]
        # 移植元同様に大文字小文字を区別しない（区別すると "Bob" が先頭になる）
        assert asc_names == ["alice", "Bob", "carol"]
        assert desc_names == ["carol", "Bob", "alice"]

    async def test_sort_by_name_reverses_rows_with_same_name(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        group: Group,
    ) -> None:
        """同じ表示名のユーザーがいても昇順と降順で並びが完全に反転すること"""
        await _add_members(session, tenant.id, group.id, ["Same", "Same", "Same"])

        async with client as c:
            asc_ids = await _get_member_ids(c, group.id, admin_headers, "name,asc")
            desc_ids = await _get_member_ids(c, group.id, admin_headers, "name,desc")

        assert len(asc_ids) == 3
        assert desc_ids == list(reversed(asc_ids))

    async def test_sort_by_updated_at_reverses_rows_with_same_timestamp(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        group: Group,
    ) -> None:
        """追加日時が同値の所属ユーザーでも昇順と降順で並びが完全に反転すること"""
        await _add_members(
            session,
            tenant.id,
            group.id,
            ["m1", "m2", "m3", "m4"],
            updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )

        async with client as c:
            asc_ids = await _get_member_ids(c, group.id, admin_headers, "updatedAt,asc")
            desc_ids = await _get_member_ids(
                c, group.id, admin_headers, "updatedAt,desc"
            )

        assert len(asc_ids) == 4
        assert desc_ids == list(reversed(asc_ids))

    async def test_sort_by_role_reverses_rows(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        group_with_admin_member: Group,
    ) -> None:
        """権限順の昇順は一般が先頭、降順はチーム管理者が先頭になり並びが反転すること"""
        await _add_members(
            session, tenant.id, group_with_admin_member.id, ["u1", "u2", "u3"]
        )

        async with client as c:
            asc_res = await c.get(
                f"/api/admin/groups/{group_with_admin_member.id}/users",
                headers=admin_headers,
                params={"sort": "role,asc"},
            )
            desc_res = await c.get(
                f"/api/admin/groups/{group_with_admin_member.id}/users",
                headers=admin_headers,
                params={"sort": "role,desc"},
            )

        assert asc_res.status_code == 200
        assert desc_res.status_code == 200
        asc_content = asc_res.json()["content"]
        desc_content = desc_res.json()["content"]
        assert asc_content[-1]["groupAdmin"] is True
        assert desc_content[0]["groupAdmin"] is True
        assert [u["userId"] for u in desc_content] == list(
            reversed([u["userId"] for u in asc_content])
        )

    async def test_sort_direction_is_case_insensitive(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        group: Group,
    ) -> None:
        """ソート方向を大文字(DESC)で指定しても降順になること"""
        await _add_members(session, tenant.id, group.id, ["alpha", "zulu"])

        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group.id}/users",
                headers=admin_headers,
                params={"sort": "name,DESC"},
            )

        assert response.status_code == 200
        names = [u["name"] for u in response.json()["content"]]
        assert names == ["zulu", "alpha"]


async def _get_members_by_role(
    client: AsyncClient, group_id: str, headers: dict, params: dict
) -> dict:
    """所属ユーザー一覧を取得し、レスポンス本文を返す。"""
    async with client as c:
        response = await c.get(
            f"/api/admin/groups/{group_id}/users", headers=headers, params=params
        )
    assert response.status_code == 200
    return response.json()


class TestGroupUsersRoleFilter:
    """GET /api/admin/groups/{groupId}/users の role 絞り込み（Issue #237）"""

    @pytest.fixture
    async def group_with_members(
        self, session: AsyncSession, tenant: Tenant, group_with_admin_member: Group
    ) -> Group:
        """チーム管理者1名（member_user）と一般2名（u1・u2）が所属するグループ"""
        await _add_members(session, tenant.id, group_with_admin_member.id, ["u1", "u2"])
        return group_with_admin_member

    @pytest.mark.parametrize("role", ["ADMIN", "admin", "Admin"])
    async def test_admin_returns_group_admins_only(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        member_user: User,
        group_with_members: Group,
        role: str,
    ) -> None:
        """大文字小文字を区別せず、ADMINでチーム管理者だけを返すこと"""
        body = await _get_members_by_role(
            client, group_with_members.id, admin_headers, {"role": role}
        )

        assert body["totalElements"] == 1
        assert [u["userId"] for u in body["content"]] == [str(member_user.id)]
        assert body["content"][0]["groupAdmin"] is True

    @pytest.mark.parametrize("role", ["USER", "user", "User"])
    async def test_user_returns_non_admins_only(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_members: Group,
        role: str,
    ) -> None:
        """大文字小文字を区別せず、USERで一般の所属ユーザーだけを返すこと"""
        body = await _get_members_by_role(
            client, group_with_members.id, admin_headers, {"role": role}
        )

        assert body["totalElements"] == 2
        assert [u["name"] for u in body["content"]] == ["u1", "u2"]
        assert all(u["groupAdmin"] is False for u in body["content"])

    @pytest.mark.parametrize("role", ["SYSTEM", "foo", " ADMIN", "ADMIN "])
    async def test_unknown_role_returns_empty(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_members: Group,
        role: str,
    ) -> None:
        """未知の値（前後に空白が付いた値を含む）ではエラーにせず0件を返すこと"""
        body = await _get_members_by_role(
            client, group_with_members.id, admin_headers, {"role": role}
        )

        assert body["totalElements"] == 0
        assert body["content"] == []

    @pytest.mark.parametrize("role", ["", "   "])
    async def test_blank_role_returns_all(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_members: Group,
        role: str,
    ) -> None:
        """空文字・空白のみの指定では絞り込まないこと"""
        body = await _get_members_by_role(
            client, group_with_members.id, admin_headers, {"role": role}
        )

        assert body["totalElements"] == 3

    async def test_no_role_returns_all(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_members: Group,
    ) -> None:
        """roleを指定しなければ絞り込まないこと"""
        body = await _get_members_by_role(
            client, group_with_members.id, admin_headers, {}
        )

        assert body["totalElements"] == 3


class TestGroupUsersWithUsage:
    """GET /api/admin/groups/{groupId}/users?includeUsage=true (NAW-1172)"""

    async def test_include_usage_false_omits_total_credits(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_admin_member: Group,
    ) -> None:
        """includeUsage未指定時はtotalCreditsがレスポンスに含まれないこと"""
        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group_with_admin_member.id}/users",
                headers=admin_headers,
            )

        assert response.status_code == 200
        assert "totalCredits" not in response.json()["content"][0]

    async def test_include_usage_true_returns_total_credits(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        usage_plan: Plan,
        group_with_admin_member: Group,
        member_user: User,
    ) -> None:
        """includeUsage=trueの場合、請求期間内のtotalCreditsが返ること"""
        await _create_active_subscription(session, tenant.id, usage_plan.id)
        session.add(_token_usage(tenant.id, member_user.id, input_credits=42))
        await session.commit()

        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group_with_admin_member.id}/users",
                headers=admin_headers,
                params={"includeUsage": "true"},
            )

        assert response.status_code == 200
        assert response.json()["content"][0]["totalCredits"] == 42

    async def test_include_usage_true_without_subscription_omits_total_credits(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_admin_member: Group,
    ) -> None:
        """有効なサブスクリプションがない場合、totalCreditsが含まれないこと"""
        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group_with_admin_member.id}/users",
                headers=admin_headers,
                params={"includeUsage": "true"},
            )

        assert response.status_code == 200
        assert "totalCredits" not in response.json()["content"][0]

    async def test_sort_total_credits_without_include_usage_returns_400(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_admin_member: Group,
    ) -> None:
        """includeUsage未指定でsort=totalCreditsを指定すると400になること"""
        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group_with_admin_member.id}/users",
                headers=admin_headers,
                params={"sort": "totalCredits,desc"},
            )

        assert response.status_code == 400

    async def test_sort_total_credits_orders_by_credit_amount(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        usage_plan: Plan,
        group: Group,
        member_user: User,
        other_user: User,
    ) -> None:
        """includeUsage=trueかつsort=totalCreditsで利用クレジット降順に並ぶこと"""
        session.add(
            GroupUser(
                group_id=group.id,
                tenant_id=tenant.id,
                user_id=member_user.id,
                is_admin=False,
            )
        )
        session.add(
            GroupUser(
                group_id=group.id,
                tenant_id=tenant.id,
                user_id=other_user.id,
                is_admin=False,
            )
        )
        await session.commit()
        await _create_active_subscription(session, tenant.id, usage_plan.id)
        session.add(_token_usage(tenant.id, member_user.id, input_credits=5))
        session.add(_token_usage(tenant.id, other_user.id, input_credits=99))
        await session.commit()

        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group.id}/users",
                headers=admin_headers,
                params={"includeUsage": "true", "sort": "totalCredits,desc"},
            )

        assert response.status_code == 200
        user_ids = [u["userId"] for u in response.json()["content"]]
        assert user_ids.index(str(other_user.id)) < user_ids.index(str(member_user.id))


@pytest.fixture
async def prompt_template(session: AsyncSession, tenant: Tenant) -> PromptTemplate:
    """テスト用プロンプトテンプレート"""
    t = PromptTemplate(
        tenant_id=tenant.id,
        name="Test Template",
        description="A test template",
        system_prompt="You are a helpful assistant.",
    )
    session.add(t)
    await session.commit()
    await session.refresh(t)
    return t


@pytest.fixture
async def other_prompt_template(
    session: AsyncSession, tenant: Tenant
) -> PromptTemplate:
    """テスト用プロンプトテンプレート（未紐付け想定）"""
    t = PromptTemplate(
        tenant_id=tenant.id,
        name="Other Template",
        description="Another template",
        system_prompt="You are another assistant.",
    )
    session.add(t)
    await session.commit()
    await session.refresh(t)
    return t


@pytest.fixture
async def group_with_prompt_template(
    session: AsyncSession, tenant: Tenant, group: Group, prompt_template: PromptTemplate
) -> Group:
    """prompt_templateを紐付けたグループ"""
    gpt = GroupPromptTemplate(
        group_id=group.id, tenant_id=tenant.id, prompt_template_id=prompt_template.id
    )
    session.add(gpt)
    await session.commit()
    return group


class TestGroupPromptTemplates:
    """GET/POST/DELETE /api/admin/groups/{groupId}/prompt-templates"""

    async def test_get_group_prompt_templates_returns_spring_page_shape(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_prompt_template: Group,
        prompt_template: PromptTemplate,
    ) -> None:
        """所属テンプレート一覧がcontent/totalElements/number/size形式で返り、addedAtを含むこと"""
        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group_with_prompt_template.id}/prompt-templates",
                headers=admin_headers,
            )

        assert response.status_code == 200
        body = response.json()
        assert {"content", "totalElements", "number", "size"}.issubset(body.keys())
        assert len(body["content"]) == 1
        assert body["content"][0]["id"] == prompt_template.id
        assert body["content"][0]["addedAt"] is not None

    async def test_search_filters_by_name(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_prompt_template: Group,
        tenant: Tenant,
        session: AsyncSession,
        group: Group,
        other_prompt_template: PromptTemplate,
    ) -> None:
        """search指定時、名前・説明でフィルタされること"""
        gpt = GroupPromptTemplate(
            group_id=group.id,
            tenant_id=tenant.id,
            prompt_template_id=other_prompt_template.id,
        )
        session.add(gpt)
        await session.commit()

        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group.id}/prompt-templates",
                params={"search": "Other"},
                headers=admin_headers,
            )

        assert response.status_code == 200
        body = response.json()
        assert body["totalElements"] == 1
        assert body["content"][0]["id"] == other_prompt_template.id

    async def test_add_template_to_group(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group: Group,
        prompt_template: PromptTemplate,
    ) -> None:
        """テンプレートをグループに追加できること"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group.id}/prompt-templates",
                json={"templateIds": [prompt_template.id]},
                headers=admin_headers,
            )

        assert response.status_code == 204

    async def test_add_already_linked_is_idempotent(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_prompt_template: Group,
        prompt_template: PromptTemplate,
    ) -> None:
        """既に紐付け済みのテンプレートを追加してもエラーにならないこと"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group_with_prompt_template.id}/prompt-templates",
                json={"templateIds": [prompt_template.id]},
                headers=admin_headers,
            )

        assert response.status_code == 204

    async def test_add_empty_template_ids_returns_400(
        self, client: AsyncClient, admin_headers: dict[str, str], group: Group
    ) -> None:
        """templateIdsが空の場合400になること"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group.id}/prompt-templates",
                json={"templateIds": []},
                headers=admin_headers,
            )

        assert response.status_code == 400

    async def test_add_nonexistent_template_returns_404(
        self, client: AsyncClient, admin_headers: dict[str, str], group: Group
    ) -> None:
        """存在しないテンプレートIDの追加は404になること"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group.id}/prompt-templates",
                json={"templateIds": ["nonexistent"]},
                headers=admin_headers,
            )

        assert response.status_code == 404

    async def test_remove_template_from_group(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_prompt_template: Group,
        prompt_template: PromptTemplate,
    ) -> None:
        """テンプレートをグループから削除できること"""
        async with client as c:
            response = await c.delete(
                f"/api/admin/groups/{group_with_prompt_template.id}"
                f"/prompt-templates/{prompt_template.id}",
                headers=admin_headers,
            )

        assert response.status_code == 204

    async def test_remove_non_linked_is_idempotent(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group: Group,
        prompt_template: PromptTemplate,
    ) -> None:
        """既に非紐付けのテンプレートを削除してもエラーにならないこと"""
        async with client as c:
            response = await c.delete(
                f"/api/admin/groups/{group.id}/prompt-templates/{prompt_template.id}",
                headers=admin_headers,
            )

        assert response.status_code == 204

    async def test_remove_nonexistent_template_returns_404(
        self, client: AsyncClient, admin_headers: dict[str, str], group: Group
    ) -> None:
        """存在しないテンプレートIDの削除は404になること"""
        async with client as c:
            response = await c.delete(
                f"/api/admin/groups/{group.id}/prompt-templates/nonexistent",
                headers=admin_headers,
            )

        assert response.status_code == 404

    async def test_group_admin_can_manage_own_group_templates(
        self,
        client: AsyncClient,
        member_headers: dict[str, str],
        group_with_admin_member: Group,
        prompt_template: PromptTemplate,
    ) -> None:
        """グループ管理者は自分の管理グループのテンプレートを追加できること"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group_with_admin_member.id}/prompt-templates",
                json={"templateIds": [prompt_template.id]},
                headers=member_headers,
            )

        assert response.status_code == 204

    async def test_unrelated_user_cannot_manage_templates(
        self,
        client: AsyncClient,
        other_headers: dict[str, str],
        group: Group,
        prompt_template: PromptTemplate,
    ) -> None:
        """無関係な一般ユーザーはテンプレートを追加できないこと"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group.id}/prompt-templates",
                json={"templateIds": [prompt_template.id]},
                headers=other_headers,
            )

        assert response.status_code == 403


@pytest.fixture
async def assistant(session: AsyncSession, tenant: Tenant) -> Assistant:
    """テスト用アシスタント"""
    a = Assistant(
        tenant_id=tenant.id,
        type=AssistantType.SAAS_CHAT,
        name="Test Assistant",
        description="A test assistant",
        include_history=False,
        icon_color="#112233",
    )
    session.add(a)
    await session.commit()
    await session.refresh(a)
    return a


@pytest.fixture
async def other_assistant(session: AsyncSession, tenant: Tenant) -> Assistant:
    """テスト用アシスタント（未紐付け想定）"""
    a = Assistant(
        tenant_id=tenant.id,
        type=AssistantType.SAAS_CHAT,
        name="Other Assistant",
        description="Another assistant",
        include_history=True,
        icon_color="#445566",
    )
    session.add(a)
    await session.commit()
    await session.refresh(a)
    return a


@pytest.fixture
async def secure_assistant(session: AsyncSession, tenant: Tenant) -> Assistant:
    """種別フィルタ用SECUREアシスタント"""
    a = Assistant(
        tenant_id=tenant.id,
        type=AssistantType.SECURE,
        name="Secure Assistant",
        description="Secure assistant",
        include_history=False,
        icon_color="#778899",
    )
    session.add(a)
    await session.commit()
    await session.refresh(a)
    return a


@pytest.fixture
async def assistant_category(
    session: AsyncSession, tenant: Tenant, admin_user: User
) -> AssistantCategory:
    """テスト用アシスタントカテゴリ"""
    c = AssistantCategory(
        tenant_id=tenant.id,
        name="Category A",
        description="Category for assistants",
        updated_user_id=admin_user.id,
    )
    session.add(c)
    await session.commit()
    await session.refresh(c)
    return c


@pytest.fixture
async def categorized_assistant(
    session: AsyncSession, tenant: Tenant, assistant_category: AssistantCategory
) -> Assistant:
    """カテゴリを持つアシスタント"""
    a = Assistant(
        tenant_id=tenant.id,
        type=AssistantType.SAAS_RAG,
        name="Categorized Assistant",
        description="Assistant with category",
        include_history=True,
        icon_color="#AABBCC",
    )
    session.add(a)
    await session.flush()
    session.add(
        AssistantCategoryMapping(
            assistant_id=a.id,
            category_id=assistant_category.id,
            tenant_id=tenant.id,
        )
    )
    await session.commit()
    await session.refresh(a)
    return a


@pytest.fixture
async def group_with_assistant(
    session: AsyncSession, tenant: Tenant, group: Group, assistant: Assistant
) -> Group:
    """assistantを紐付けたグループ"""
    ga = GroupAssistant(
        group_id=group.id, tenant_id=tenant.id, assistant_id=assistant.id
    )
    session.add(ga)
    await session.commit()
    return group


class TestGroupAssistants:
    """GET/POST/DELETE /api/admin/groups/{groupId}/assistants"""

    async def test_get_group_assistants_returns_spring_page_shape(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_assistant: Group,
        assistant: Assistant,
    ) -> None:
        """所属アシスタント一覧がcontent/totalElements/number/size形式で返り、addedAtを含むこと"""
        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group_with_assistant.id}/assistants",
                headers=admin_headers,
            )

        assert response.status_code == 200
        body = response.json()
        assert {"content", "totalElements", "number", "size"}.issubset(body.keys())
        assert len(body["content"]) == 1
        assert body["content"][0]["id"] == assistant.id
        assert body["content"][0]["addedAt"] is not None

    async def test_search_filters_by_name_or_description(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group: Group,
        tenant: Tenant,
        session: AsyncSession,
        assistant: Assistant,
        other_assistant: Assistant,
    ) -> None:
        """search指定時、名前・説明でフィルタされること"""
        session.add(
            GroupAssistant(
                group_id=group.id, tenant_id=tenant.id, assistant_id=assistant.id
            )
        )
        session.add(
            GroupAssistant(
                group_id=group.id, tenant_id=tenant.id, assistant_id=other_assistant.id
            )
        )
        await session.commit()

        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group.id}/assistants",
                params={"search": "Other"},
                headers=admin_headers,
            )

        assert response.status_code == 200
        body = response.json()
        assert body["totalElements"] == 1
        assert body["content"][0]["id"] == other_assistant.id

    async def test_type_filter_returns_matching_assistants(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group: Group,
        tenant: Tenant,
        session: AsyncSession,
        assistant: Assistant,
        secure_assistant: Assistant,
    ) -> None:
        """type指定時、指定種別のアシスタントのみ返ること"""
        session.add(
            GroupAssistant(
                group_id=group.id, tenant_id=tenant.id, assistant_id=assistant.id
            )
        )
        session.add(
            GroupAssistant(
                group_id=group.id,
                tenant_id=tenant.id,
                assistant_id=secure_assistant.id,
            )
        )
        await session.commit()

        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group.id}/assistants",
                params={"type": "SECURE"},
                headers=admin_headers,
            )

        assert response.status_code == 200
        body = response.json()
        assert body["totalElements"] == 1
        assert body["content"][0]["id"] == secure_assistant.id

    async def test_category_none_filter_returns_uncategorized_assistants(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group: Group,
        tenant: Tenant,
        session: AsyncSession,
        assistant: Assistant,
        categorized_assistant: Assistant,
    ) -> None:
        """categoryId=NONE指定時、カテゴリ未設定のアシスタントのみ返ること"""
        session.add(
            GroupAssistant(
                group_id=group.id, tenant_id=tenant.id, assistant_id=assistant.id
            )
        )
        session.add(
            GroupAssistant(
                group_id=group.id,
                tenant_id=tenant.id,
                assistant_id=categorized_assistant.id,
            )
        )
        await session.commit()

        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group.id}/assistants",
                params={"categoryId": "NONE"},
                headers=admin_headers,
            )

        assert response.status_code == 200
        body = response.json()
        assert body["totalElements"] == 1
        assert body["content"][0]["id"] == assistant.id

    async def test_add_assistant_to_group(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group: Group,
        assistant: Assistant,
    ) -> None:
        """アシスタントをグループに追加できること"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group.id}/assistants",
                json={"assistantIds": [assistant.id]},
                headers=admin_headers,
            )

        assert response.status_code == 204

    async def test_add_already_linked_is_idempotent(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_assistant: Group,
        assistant: Assistant,
    ) -> None:
        """既に紐付け済みのアシスタントを追加してもエラーにならないこと"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group_with_assistant.id}/assistants",
                json={"assistantIds": [assistant.id]},
                headers=admin_headers,
            )

        assert response.status_code == 204

    async def test_add_empty_assistant_ids_returns_400(
        self, client: AsyncClient, admin_headers: dict[str, str], group: Group
    ) -> None:
        """assistantIdsが空の場合400になること"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group.id}/assistants",
                json={"assistantIds": []},
                headers=admin_headers,
            )

        assert response.status_code == 400

    async def test_add_nonexistent_assistant_returns_404(
        self, client: AsyncClient, admin_headers: dict[str, str], group: Group
    ) -> None:
        """存在しないアシスタントIDの追加は404になること"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group.id}/assistants",
                json={"assistantIds": ["nonexistent"]},
                headers=admin_headers,
            )

        assert response.status_code == 404

    async def test_remove_assistant_from_group(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group_with_assistant: Group,
        assistant: Assistant,
    ) -> None:
        """アシスタントをグループから削除できること"""
        async with client as c:
            response = await c.delete(
                f"/api/admin/groups/{group_with_assistant.id}/assistants/{assistant.id}",
                headers=admin_headers,
            )

        assert response.status_code == 204

    async def test_remove_non_linked_is_idempotent(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        group: Group,
        assistant: Assistant,
    ) -> None:
        """既に非紐付けのアシスタントを削除してもエラーにならないこと"""
        async with client as c:
            response = await c.delete(
                f"/api/admin/groups/{group.id}/assistants/{assistant.id}",
                headers=admin_headers,
            )

        assert response.status_code == 204

    async def test_remove_nonexistent_assistant_returns_404(
        self, client: AsyncClient, admin_headers: dict[str, str], group: Group
    ) -> None:
        """存在しないアシスタントIDの削除は404になること"""
        async with client as c:
            response = await c.delete(
                f"/api/admin/groups/{group.id}/assistants/nonexistent",
                headers=admin_headers,
            )

        assert response.status_code == 404

    async def test_group_admin_can_manage_own_group_assistants(
        self,
        client: AsyncClient,
        member_headers: dict[str, str],
        group_with_admin_member: Group,
        assistant: Assistant,
    ) -> None:
        """グループ管理者は自分の管理グループのアシスタントを追加できること"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group_with_admin_member.id}/assistants",
                json={"assistantIds": [assistant.id]},
                headers=member_headers,
            )

        assert response.status_code == 204

    async def test_unrelated_user_cannot_manage_assistants(
        self,
        client: AsyncClient,
        other_headers: dict[str, str],
        group: Group,
        assistant: Assistant,
    ) -> None:
        """無関係な一般ユーザーはアシスタントを追加できないこと"""
        async with client as c:
            response = await c.post(
                f"/api/admin/groups/{group.id}/assistants",
                json={"assistantIds": [assistant.id]},
                headers=other_headers,
            )

        assert response.status_code == 403


SAME_TIMESTAMP = datetime(2026, 1, 1, tzinfo=timezone.utc)


async def _add_groups(session: AsyncSession, tenant_id: str, names: list[str]) -> None:
    """指定した名前のグループを同じ更新日時で作成する。"""
    for name in names:
        session.add(
            Group(
                tenant_id=tenant_id,
                name=name,
                created_at=SAME_TIMESTAMP,
                updated_at=SAME_TIMESTAMP,
            )
        )
    await session.commit()


class TestListGroupsSort:
    """GET /api/admin/groups・/api/admin/all-groups の並べ替え（Issue #225）"""

    @pytest.mark.parametrize("path", ["/api/admin/groups", "/api/admin/all-groups"])
    async def test_sort_by_name_reverses_rows_with_same_name(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        path: str,
    ) -> None:
        """同名のグループがあっても昇順と降順で並びが完全に反転すること"""
        await _add_groups(session, tenant.id, ["Same", "Same", "Same"])

        async with client as c:
            asc_res = await c.get(
                path, headers=admin_headers, params={"sort": "name,asc"}
            )
            desc_res = await c.get(
                path, headers=admin_headers, params={"sort": "name,desc"}
            )

        assert asc_res.status_code == 200
        assert desc_res.status_code == 200
        asc_ids = [g["id"] for g in asc_res.json()["data"]]
        desc_ids = [g["id"] for g in desc_res.json()["data"]]
        assert len(asc_ids) == 3
        assert desc_ids == list(reversed(asc_ids))

    async def test_sort_direction_is_case_insensitive(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
    ) -> None:
        """ソート方向を大文字(DESC)で指定しても降順になること"""
        await _add_groups(session, tenant.id, ["alpha", "zulu"])

        async with client as c:
            response = await c.get(
                "/api/admin/groups",
                headers=admin_headers,
                params={"sort": "name,DESC"},
            )

        assert response.status_code == 200
        assert [g["name"] for g in response.json()["data"]] == ["zulu", "alpha"]

    async def test_multiple_sort_params_are_applied_in_order(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
    ) -> None:
        """sortを複数指定すると、第1キーが同値の行を第2キーで並べること"""
        session.add_all(
            [
                Group(
                    tenant_id=tenant.id,
                    name="Same",
                    updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                ),
                Group(
                    tenant_id=tenant.id,
                    name="Same",
                    updated_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
                ),
                Group(
                    tenant_id=tenant.id,
                    name="Other",
                    updated_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
                ),
            ]
        )
        await session.commit()

        async with client as c:
            response = await c.get(
                "/api/admin/groups",
                headers=admin_headers,
                params=[("sort", "name,desc"), ("sort", "updatedAt,asc")],
            )

        assert response.status_code == 200
        data = response.json()["data"]
        assert [g["name"] for g in data] == ["Same", "Same", "Other"]
        assert data[0]["updatedAt"] < data[1]["updatedAt"]

    async def test_empty_sort_falls_back_to_default(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
    ) -> None:
        """sort=（空）の場合は既定の更新日時の降順になること"""
        session.add_all(
            [
                Group(
                    tenant_id=tenant.id,
                    name="old",
                    updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                ),
                Group(
                    tenant_id=tenant.id,
                    name="new",
                    updated_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
                ),
            ]
        )
        await session.commit()

        async with client as c:
            response = await c.get(
                "/api/admin/groups", headers=admin_headers, params={"sort": ""}
            )

        assert response.status_code == 200
        assert [g["name"] for g in response.json()["data"]] == ["new", "old"]


async def _add_categorized_assistants(
    session: AsyncSession, tenant_id: str, user_id: UUID, group_id: str | None = None
) -> dict[str, str]:
    """カテゴリ順の並べ替え確認用に、カテゴリ付きのアシスタントを3件作る。

    カテゴリ名は ID の昇順に Charlie・Alpha・Bravo とする。a3 は Charlie と Alpha の2つを持ち、
    表示用の先頭カテゴリ（ID 昇順）は Charlie になる。

    Parameters
    ----------
    session : AsyncSession
        テスト用の DB セッション。
    tenant_id : str
        テナント ID。
    user_id : UUID
        カテゴリの更新ユーザー ID。
    group_id : str | None
        指定した場合、3件をこのグループに追加日時の順（a1, a2, a3）で所属させる。

    Returns
    -------
    dict[str, str]
        アシスタント名（a1〜a3）からアシスタント ID への対応。
    """
    category_names = {"cat-1": "Charlie", "cat-2": "Alpha", "cat-3": "Bravo"}
    for category_id, name in category_names.items():
        session.add(
            AssistantCategory(
                id=category_id,
                tenant_id=tenant_id,
                name=name,
                updated_user_id=user_id,
            )
        )
    categories_by_assistant = {
        "a1": ["cat-2"],
        "a2": ["cat-3"],
        "a3": ["cat-1", "cat-2"],
    }
    ids: dict[str, str] = {}
    for index, (name, category_ids) in enumerate(categories_by_assistant.items()):
        assistant = Assistant(
            tenant_id=tenant_id,
            type=AssistantType.SAAS_CHAT,
            name=name,
            include_history=False,
        )
        session.add(assistant)
        await session.flush()
        ids[name] = assistant.id
        for category_id in category_ids:
            session.add(
                AssistantCategoryMapping(
                    assistant_id=assistant.id,
                    category_id=category_id,
                    tenant_id=tenant_id,
                )
            )
        if group_id is not None:
            session.add(
                GroupAssistant(
                    group_id=group_id,
                    tenant_id=tenant_id,
                    assistant_id=assistant.id,
                    updated_at=datetime(2026, 1, 1 + index, tzinfo=timezone.utc),
                )
            )
    await session.commit()
    return ids


class TestGroupMembersSort:
    """GET /api/admin/groups/{groupId}/assistants・prompt-templates の並べ替え（Issue #225）"""

    async def test_assistants_sort_by_added_at_reverses_rows_with_same_timestamp(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        group: Group,
    ) -> None:
        """追加日時が同値の所属アシスタントでも昇順と降順で並びが完全に反転すること"""
        for i in range(3):
            assistant = Assistant(
                tenant_id=tenant.id,
                type=AssistantType.SAAS_CHAT,
                name=f"a{i}",
                include_history=False,
            )
            session.add(assistant)
            await session.flush()
            session.add(
                GroupAssistant(
                    group_id=group.id,
                    tenant_id=tenant.id,
                    assistant_id=assistant.id,
                    updated_at=SAME_TIMESTAMP,
                )
            )
        await session.commit()

        async with client as c:
            asc_res = await c.get(
                f"/api/admin/groups/{group.id}/assistants",
                headers=admin_headers,
                params={"sort": "addedAt,asc"},
            )
            desc_res = await c.get(
                f"/api/admin/groups/{group.id}/assistants",
                headers=admin_headers,
                params={"sort": "addedAt,DESC"},
            )

        assert asc_res.status_code == 200
        assert desc_res.status_code == 200
        asc_ids = [a["id"] for a in asc_res.json()["content"]]
        desc_ids = [a["id"] for a in desc_res.json()["content"]]
        assert len(asc_ids) == 3
        assert desc_ids == list(reversed(asc_ids))

    async def test_assistants_sort_direction_is_case_insensitive(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        group: Group,
    ) -> None:
        """所属アシスタントのソート方向を大文字(DESC)で指定しても降順になること"""
        for name in ["alpha", "zulu"]:
            assistant = Assistant(
                tenant_id=tenant.id,
                type=AssistantType.SAAS_CHAT,
                name=name,
                include_history=False,
            )
            session.add(assistant)
            await session.flush()
            session.add(
                GroupAssistant(
                    group_id=group.id, tenant_id=tenant.id, assistant_id=assistant.id
                )
            )
        await session.commit()

        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group.id}/assistants",
                headers=admin_headers,
                params={"sort": "name,DESC"},
            )

        assert response.status_code == 200
        assert [a["name"] for a in response.json()["content"]] == ["zulu", "alpha"]

    async def test_assistants_sort_by_category_uses_first_category_name(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        admin_user: User,
        group: Group,
    ) -> None:
        """sort=category で先頭カテゴリ（ID昇順）の名前順になり、行が重複しないこと"""
        ids = await _add_categorized_assistants(
            session, tenant.id, admin_user.id, group.id
        )

        async with client as c:
            asc_res = await c.get(
                f"/api/admin/groups/{group.id}/assistants",
                headers=admin_headers,
                params={"sort": "category,asc"},
            )
            desc_res = await c.get(
                f"/api/admin/groups/{group.id}/assistants",
                headers=admin_headers,
                params={"sort": "category,desc"},
            )

        assert asc_res.status_code == 200
        assert desc_res.status_code == 200
        # Alpha(a1)・Bravo(a2)・Charlie(a3)。a3 は Alpha も持つが先頭は Charlie
        assert [a["id"] for a in asc_res.json()["content"]] == [
            ids["a1"],
            ids["a2"],
            ids["a3"],
        ]
        assert asc_res.json()["totalElements"] == 3
        assert [a["id"] for a in desc_res.json()["content"]] == [
            ids["a3"],
            ids["a2"],
            ids["a1"],
        ]

    async def test_assistants_sort_by_category_with_server_filter(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        admin_user: User,
        group: Group,
    ) -> None:
        """サーバー種別で絞り込んだうえでカテゴリ順に並べられること"""
        ids = await _add_categorized_assistants(
            session, tenant.id, admin_user.id, group.id
        )
        # 絞り込みで除外されることを確かめるため、別種別のアシスタントを所属させる
        secure = Assistant(
            tenant_id=tenant.id,
            type=AssistantType.SECURE,
            name="secure",
            include_history=False,
        )
        session.add(secure)
        await session.flush()
        session.add(
            GroupAssistant(
                group_id=group.id, tenant_id=tenant.id, assistant_id=secure.id
            )
        )
        await session.commit()

        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group.id}/assistants",
                headers=admin_headers,
                params={"type": "SAAS_CHAT", "sort": "category,desc"},
            )

        assert response.status_code == 200
        assert [a["id"] for a in response.json()["content"]] == [
            ids["a3"],
            ids["a2"],
            ids["a1"],
        ]
        assert response.json()["totalElements"] == 3

    async def test_prompt_templates_sort_by_added_at_reverses_rows_with_same_timestamp(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        group: Group,
    ) -> None:
        """追加日時が同値の所属テンプレートでも昇順と降順で並びが完全に反転すること"""
        for i in range(3):
            template = PromptTemplate(
                tenant_id=tenant.id,
                name=f"t{i}",
                description="d",
                system_prompt="p",
            )
            session.add(template)
            await session.flush()
            session.add(
                GroupPromptTemplate(
                    group_id=group.id,
                    tenant_id=tenant.id,
                    prompt_template_id=template.id,
                    updated_at=SAME_TIMESTAMP,
                )
            )
        await session.commit()

        async with client as c:
            asc_res = await c.get(
                f"/api/admin/groups/{group.id}/prompt-templates",
                headers=admin_headers,
                params={"sort": "addedAt,asc"},
            )
            desc_res = await c.get(
                f"/api/admin/groups/{group.id}/prompt-templates",
                headers=admin_headers,
                params={"sort": "addedAt,DESC"},
            )

        assert asc_res.status_code == 200
        assert desc_res.status_code == 200
        asc_ids = [t["id"] for t in asc_res.json()["content"]]
        desc_ids = [t["id"] for t in desc_res.json()["content"]]
        assert len(asc_ids) == 3
        assert desc_ids == list(reversed(asc_ids))

    async def test_prompt_templates_sort_direction_is_case_insensitive(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        group: Group,
    ) -> None:
        """所属テンプレートのソート方向を大文字(DESC)で指定しても降順になること"""
        for name in ["alpha", "zulu"]:
            template = PromptTemplate(
                tenant_id=tenant.id, name=name, description="d", system_prompt="p"
            )
            session.add(template)
            await session.flush()
            session.add(
                GroupPromptTemplate(
                    group_id=group.id,
                    tenant_id=tenant.id,
                    prompt_template_id=template.id,
                )
            )
        await session.commit()

        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group.id}/prompt-templates",
                headers=admin_headers,
                params={"sort": "name,DESC"},
            )

        assert response.status_code == 200
        assert [t["name"] for t in response.json()["content"]] == ["zulu", "alpha"]


class TestGroupUsersExcludeSystem:
    """GET /api/admin/groups/{groupId}/users の SYSTEM 除外（Issue #225）"""

    async def test_excludes_system_users(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        session: AsyncSession,
        tenant: Tenant,
        group_with_admin_member: Group,
    ) -> None:
        """SYSTEM権限の所属ユーザーは一覧にも総件数にも含まれないこと（移植元 NAW-1096）"""
        system_user = User(
            id=uuid4(),
            tenant_id=tenant.id,
            login_id="system-member",
            name="System",
            role=UserRole.SYSTEM,
            is_required_password_reset=False,
        )
        session.add(system_user)
        await session.flush()
        session.add(
            GroupUser(
                group_id=group_with_admin_member.id,
                tenant_id=tenant.id,
                user_id=system_user.id,
                is_admin=False,
            )
        )
        await session.commit()

        async with client as c:
            response = await c.get(
                f"/api/admin/groups/{group_with_admin_member.id}/users",
                headers=admin_headers,
            )

        assert response.status_code == 200
        body = response.json()
        assert body["totalElements"] == 1
        assert str(system_user.id) not in [u["userId"] for u in body["content"]]
