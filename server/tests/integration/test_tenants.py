from datetime import date, datetime, timezone
from unittest.mock import patch

import pytest

from app.core.azure_cost_client import AzureCostQueryResult
from app.core.security import create_access_token
from app.models.plan import Plan
from app.models.tenant import Tenant
from app.models.tenant_resource import TenantResource, TenantResourceType
from app.models.user import User, UserRole
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from tests.integration.factories import (
    auth_headers,
    build_token_usage,
    create_active_subscription,
    create_plan,
    create_tenant,
    create_user,
)


@pytest.fixture
async def tenant(session: AsyncSession) -> Tenant:
    """テスト用テナント"""
    return await create_tenant(
        session, "tenants-test-tenant", max_usage_based_credits_per_month=500
    )


@pytest.fixture
async def other_tenant(session: AsyncSession) -> Tenant:
    """テスト用の別テナント"""
    return await create_tenant(
        session, "tenants-test-other-tenant", max_usage_based_credits_per_month=500
    )


@pytest.fixture
async def admin_user(session: AsyncSession, tenant: Tenant) -> User:
    """テスト用テナント管理者"""
    return await create_user(
        session, tenant.id, "tenants-admin-test", "Admin", UserRole.ADMIN
    )


@pytest.fixture
async def normal_user(session: AsyncSession, tenant: Tenant) -> User:
    """テスト用一般ユーザー"""
    return await create_user(session, tenant.id, "tenants-user-test", "User")


@pytest.fixture
async def other_tenant_admin_user(session: AsyncSession, other_tenant: Tenant) -> User:
    """別テナントの管理者ユーザー"""
    return await create_user(
        session,
        other_tenant.id,
        "tenants-other-admin-test",
        "Other Admin",
        UserRole.ADMIN,
    )


@pytest.fixture
async def plan(session: AsyncSession) -> Plan:
    """テナントに紐づけるプランを用意する。"""
    return await create_plan(session, "tenants-test-plan")


@pytest.fixture
async def tenant_resource(session: AsyncSession, tenant: Tenant) -> TenantResource:
    """テナントに紐づくリソースを用意する。"""
    resource = TenantResource(
        tenant_id=tenant.id,
        type=TenantResourceType.AZURE_OPENAI,
        description="test resource",
    )
    session.add(resource)
    await session.commit()
    await session.refresh(resource)
    return resource


class TestTenantsRouter:
    """テナント関連エンドポイントのテスト。"""

    class TestGetTenantDetails:
        """テナント詳細取得のテスト。"""

        async def test_get_tenant_details_with_subscription_and_resources(
            self,
            client: AsyncClient,
            session: AsyncSession,
            tenant: Tenant,
            admin_user: User,
            plan: Plan,
            tenant_resource: TenantResource,
        ) -> None:
            """サブスクリプション・リソースを持つテナントを管理者が取得すると、詳細情報が正しく返ること"""
            await create_active_subscription(session, tenant.id, plan.id)

            async with client as ac:
                response = await ac.get(
                    "/api/admin/tenants",
                    headers=auth_headers(admin_user.login_id, tenant.id),
                )

            assert response.status_code == 200
            body = response.json()
            assert body["tenantId"] == tenant.id
            assert body["tenantName"] == tenant.name
            assert body["maxUsageBasedCreditsPerMonth"] == 500
            assert len(body["resources"]) == 1
            assert body["resources"][0]["id"] == tenant_resource.id
            assert body["resources"][0]["type"] == "AZURE_OPENAI"
            assert body["subscription"]["plan"]["id"] == plan.id
            assert body["subscription"]["plan"]["maxCreditsPerMonth"] == 1000

        async def test_get_tenant_details_without_active_subscription(
            self, client: AsyncClient, tenant: Tenant, admin_user: User
        ) -> None:
            """有効なサブスクリプションがない場合subscriptionがnullになること"""
            async with client as ac:
                response = await ac.get(
                    "/api/admin/tenants",
                    headers=auth_headers(admin_user.login_id, tenant.id),
                )

            assert response.status_code == 200
            assert response.json()["subscription"] is None

        async def test_get_tenant_details_without_authentication(
            self, client: AsyncClient, tenant: Tenant
        ) -> None:
            """未認証で401になること"""
            async with client as ac:
                response = await ac.get(
                    "/api/admin/tenants", headers={"X-Tenant-ID": tenant.id}
                )

            assert response.status_code == 401

        async def test_get_tenant_details_forbidden_for_non_admin(
            self, client: AsyncClient, tenant: Tenant, normal_user: User
        ) -> None:
            """一般ユーザーで403になること"""
            async with client as ac:
                response = await ac.get(
                    "/api/admin/tenants",
                    headers=auth_headers(normal_user.login_id, tenant.id),
                )

            assert response.status_code == 403

        async def test_get_tenant_details_forbidden_when_tenant_header_mismatch(
            self,
            client: AsyncClient,
            tenant: Tenant,
            admin_user: User,
            other_tenant: Tenant,
        ) -> None:
            """JWTと異なるX-Tenant-IDヘッダーで403になること"""
            token = create_access_token(admin_user.login_id, tenant.id)
            async with client as ac:
                response = await ac.get(
                    "/api/admin/tenants",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "X-Tenant-ID": other_tenant.id,
                    },
                )

            assert response.status_code == 403

    class TestPatchAdminTenant:
        """管理者によるテナント更新のテスト。"""

        async def test_patch_tenant_name_only(
            self, client: AsyncClient, tenant: Tenant, admin_user: User
        ) -> None:
            """tenantNameのみ送信すると、名前のみ更新されクレジット上限は変化しないこと"""
            async with client as ac:
                response = await ac.patch(
                    f"/api/admin/tenants/{tenant.id}",
                    json={"tenantName": "New Name"},
                    headers=auth_headers(admin_user.login_id, tenant.id),
                )

            assert response.status_code == 200
            body = response.json()
            assert body["tenantName"] == "New Name"
            assert body["maxUsageBasedCreditsPerMonth"] == 500

        async def test_patch_max_usage_based_credits_only(
            self, client: AsyncClient, tenant: Tenant, admin_user: User
        ) -> None:
            """maxUsageBasedCreditsPerMonthのみ送信すると上限のみ更新されること"""
            async with client as ac:
                response = await ac.patch(
                    f"/api/admin/tenants/{tenant.id}",
                    json={"maxUsageBasedCreditsPerMonth": 999},
                    headers=auth_headers(admin_user.login_id, tenant.id),
                )

            assert response.status_code == 200
            body = response.json()
            assert body["tenantName"] == tenant.name
            assert body["maxUsageBasedCreditsPerMonth"] == 999

        async def test_patch_max_usage_based_credits_null_resets_to_zero(
            self, client: AsyncClient, tenant: Tenant, admin_user: User
        ) -> None:
            """maxUsageBasedCreditsPerMonthにnullを指定すると0にリセットされること"""
            async with client as ac:
                response = await ac.patch(
                    f"/api/admin/tenants/{tenant.id}",
                    json={"maxUsageBasedCreditsPerMonth": None},
                    headers=auth_headers(admin_user.login_id, tenant.id),
                )

            assert response.status_code == 200
            assert response.json()["maxUsageBasedCreditsPerMonth"] == 0

        async def test_patch_both_fields(
            self, client: AsyncClient, tenant: Tenant, admin_user: User
        ) -> None:
            """両キーを送信すると両方更新されること"""
            async with client as ac:
                response = await ac.patch(
                    f"/api/admin/tenants/{tenant.id}",
                    json={
                        "tenantName": "Both Name",
                        "maxUsageBasedCreditsPerMonth": 42,
                    },
                    headers=auth_headers(admin_user.login_id, tenant.id),
                )

            assert response.status_code == 200
            body = response.json()
            assert body["tenantName"] == "Both Name"
            assert body["maxUsageBasedCreditsPerMonth"] == 42

        async def test_patch_empty_body_does_not_update(
            self, client: AsyncClient, tenant: Tenant, admin_user: User
        ) -> None:
            """空ボディの場合更新されず現状が返ること"""
            async with client as ac:
                response = await ac.patch(
                    f"/api/admin/tenants/{tenant.id}",
                    json={},
                    headers=auth_headers(admin_user.login_id, tenant.id),
                )

            assert response.status_code == 200
            body = response.json()
            assert body["tenantName"] == tenant.name
            assert body["maxUsageBasedCreditsPerMonth"] == 500

        async def test_patch_returns_400_when_usage_exceeds_new_limit(
            self,
            client: AsyncClient,
            session: AsyncSession,
            tenant: Tenant,
            admin_user: User,
            plan: Plan,
        ) -> None:
            """請求期間内利用クレジットが新上限以上のとき400になること"""
            await create_active_subscription(session, tenant.id, plan.id)
            session.add(build_token_usage(tenant.id, admin_user.id, input_credits=1500))
            await session.commit()

            async with client as ac:
                response = await ac.patch(
                    f"/api/admin/tenants/{tenant.id}",
                    # plan.max_credits_per_month(1000) + 0 = 1000 <= usage(1500)
                    json={"maxUsageBasedCreditsPerMonth": 0},
                    headers=auth_headers(admin_user.login_id, tenant.id),
                )

            assert response.status_code == 400

        async def test_patch_returns_400_for_negative_credits(
            self, client: AsyncClient, tenant: Tenant, admin_user: User
        ) -> None:
            """負の値で400になること"""
            async with client as ac:
                response = await ac.patch(
                    f"/api/admin/tenants/{tenant.id}",
                    json={"maxUsageBasedCreditsPerMonth": -1},
                    headers=auth_headers(admin_user.login_id, tenant.id),
                )

            assert response.status_code == 400

        async def test_patch_returns_400_for_null_tenant_name(
            self, client: AsyncClient, tenant: Tenant, admin_user: User
        ) -> None:
            """tenantNameキーの値がnullの場合400になること（DB列がNOT NULLのため）"""
            async with client as ac:
                response = await ac.patch(
                    f"/api/admin/tenants/{tenant.id}",
                    json={"tenantName": None},
                    headers=auth_headers(admin_user.login_id, tenant.id),
                )

            assert response.status_code == 400

        async def test_patch_returns_400_for_too_long_tenant_name(
            self, client: AsyncClient, tenant: Tenant, admin_user: User
        ) -> None:
            """tenantNameがDB列の上限(32文字)を超える場合400になること"""
            async with client as ac:
                response = await ac.patch(
                    f"/api/admin/tenants/{tenant.id}",
                    json={"tenantName": "a" * 33},
                    headers=auth_headers(admin_user.login_id, tenant.id),
                )

            assert response.status_code == 400

        async def test_patch_forbidden_when_tenant_path_mismatch(
            self,
            client: AsyncClient,
            tenant: Tenant,
            admin_user: User,
            other_tenant: Tenant,
        ) -> None:
            """パスのtenantIdと認証テナントが異なる場合403になること"""
            async with client as ac:
                response = await ac.patch(
                    f"/api/admin/tenants/{other_tenant.id}",
                    json={"tenantName": "New Name"},
                    headers=auth_headers(admin_user.login_id, tenant.id),
                )

            assert response.status_code == 403

        async def test_patch_forbidden_for_non_admin(
            self, client: AsyncClient, tenant: Tenant, normal_user: User
        ) -> None:
            """一般ユーザーで403になること"""
            async with client as ac:
                response = await ac.patch(
                    f"/api/admin/tenants/{tenant.id}",
                    json={"tenantName": "New Name"},
                    headers=auth_headers(normal_user.login_id, tenant.id),
                )

            assert response.status_code == 403

    class TestGetTenantResourceCost:
        """GET /api/admin/tenants/resources/{resourceId}/cost のテスト

        Azure Cost Management APIへの実際の接続は行わず、
        `AzureCostClient.get_cost_by_resource_id` をモックして検証する。
        """

        async def test_returns_cost_list_for_owned_resource(
            self,
            client: AsyncClient,
            tenant: Tenant,
            admin_user: User,
            tenant_resource: TenantResource,
        ) -> None:
            """自テナントに紐づくリソースのコスト一覧を取得できること"""
            with patch(
                "app.services.tenant_service.AzureCostClient.get_cost_by_resource_id",
                return_value=[
                    AzureCostQueryResult(
                        resource_type="AZURE_OPENAI",
                        usage_date=date(2024, 1, 1),
                        pre_tax_cost=12.5,
                        currency="JPY",
                    )
                ],
            ) as mock_get_cost:
                async with client as ac:
                    response = await ac.get(
                        f"/api/admin/tenants/resources/{tenant_resource.id}/cost",
                        headers=auth_headers(admin_user.login_id, tenant.id),
                    )

            assert response.status_code == 200
            assert response.json() == [
                {
                    "resourceType": "AZURE_OPENAI",
                    "usageDate": "2024-01-01",
                    "preTaxCost": 12.5,
                    "currency": "JPY",
                }
            ]
            mock_get_cost.assert_called_once_with(tenant_resource.id, None, None)

        async def test_forwards_from_and_to_query_params(
            self,
            client: AsyncClient,
            tenant: Tenant,
            admin_user: User,
            tenant_resource: TenantResource,
        ) -> None:
            """from/toクエリパラメータがISO8601日時としてパースされ渡されること"""
            with patch(
                "app.services.tenant_service.AzureCostClient.get_cost_by_resource_id",
                return_value=[],
            ) as mock_get_cost:
                async with client as ac:
                    response = await ac.get(
                        f"/api/admin/tenants/resources/{tenant_resource.id}/cost",
                        params={
                            "from": "2024-01-01T00:00:00Z",
                            "to": "2024-02-01T00:00:00Z",
                        },
                        headers=auth_headers(admin_user.login_id, tenant.id),
                    )

            assert response.status_code == 200
            mock_get_cost.assert_called_once_with(
                tenant_resource.id,
                datetime(2024, 1, 1, tzinfo=timezone.utc),
                datetime(2024, 2, 1, tzinfo=timezone.utc),
            )

        async def test_returns_400_when_resource_belongs_to_other_tenant(
            self,
            client: AsyncClient,
            tenant: Tenant,
            other_tenant: Tenant,
            other_tenant_admin_user: User,
            tenant_resource: TenantResource,
        ) -> None:
            """他テナントのリソースIDを指定した場合400になること"""
            async with client as ac:
                response = await ac.get(
                    f"/api/admin/tenants/resources/{tenant_resource.id}/cost",
                    headers=auth_headers(
                        other_tenant_admin_user.login_id, other_tenant.id
                    ),
                )

            assert response.status_code == 400

        async def test_returns_400_when_resource_id_does_not_exist(
            self, client: AsyncClient, tenant: Tenant, admin_user: User
        ) -> None:
            """存在しないリソースIDを指定した場合400になること"""
            async with client as ac:
                response = await ac.get(
                    "/api/admin/tenants/resources/not-exist/cost",
                    headers=auth_headers(admin_user.login_id, tenant.id),
                )

            assert response.status_code == 400

        async def test_returns_400_for_invalid_date_format(
            self,
            client: AsyncClient,
            tenant: Tenant,
            admin_user: User,
            tenant_resource: TenantResource,
        ) -> None:
            """from/toがISO8601形式でない場合400になること"""
            async with client as ac:
                response = await ac.get(
                    f"/api/admin/tenants/resources/{tenant_resource.id}/cost",
                    params={"from": "not-a-date"},
                    headers=auth_headers(admin_user.login_id, tenant.id),
                )

            assert response.status_code == 400

        async def test_forbidden_for_non_admin(
            self,
            client: AsyncClient,
            tenant: Tenant,
            normal_user: User,
            tenant_resource: TenantResource,
        ) -> None:
            """一般ユーザーで403になること"""
            async with client as ac:
                response = await ac.get(
                    f"/api/admin/tenants/resources/{tenant_resource.id}/cost",
                    headers=auth_headers(normal_user.login_id, tenant.id),
                )

            assert response.status_code == 403
