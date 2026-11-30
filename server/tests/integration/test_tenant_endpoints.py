import pytest
from httpx import ASGITransport, AsyncClient
from uuid import uuid4

from app.core.security import create_access_token
from app.main import app
from app.models.tenant import Tenant
from app.models.tenant_endpoint import EndpointType, TenantEndpoint
from app.models.user import User, UserRole
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.fixture
async def tenant(session: AsyncSession) -> Tenant:
    """テスト用テナント"""
    t = Tenant(
        id="tenant-endpoints-test",
        name="Endpoints Test Tenant",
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
async def other_tenant(session: AsyncSession) -> Tenant:
    """テスト用の別テナント"""
    t = Tenant(
        id="tenant-endpoints-other",
        name="Other Tenant",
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
async def normal_user(session: AsyncSession, tenant: Tenant) -> User:
    """テスト用一般ユーザー"""
    u = User(
        id=uuid4(),
        tenant_id=tenant.id,
        login_id="user-test",
        name="User",
        role=UserRole.USER,
        is_required_password_reset=False,
    )
    session.add(u)
    await session.commit()
    await session.refresh(u)
    return u


@pytest.fixture
async def other_admin_user(session: AsyncSession, other_tenant: Tenant) -> User:
    """テスト用の別テナントの管理者"""
    u = User(
        id=uuid4(),
        tenant_id=other_tenant.id,
        login_id="other-admin-test",
        name="Other Admin",
        role=UserRole.ADMIN,
        is_required_password_reset=False,
    )
    session.add(u)
    await session.commit()
    await session.refresh(u)
    return u


@pytest.fixture
async def local_server_endpoint(
    session: AsyncSession, tenant: Tenant
) -> TenantEndpoint:
    """テスト用LOCAL_SERVERエンドポイント"""
    e = TenantEndpoint(
        tenant_id=tenant.id,
        type=EndpointType.LOCAL_SERVER,
        endpoint_name="Local",
        endpoint="http://localhost:8080",
        api_key="secret-key",
    )
    session.add(e)
    await session.commit()
    await session.refresh(e)
    return e


@pytest.fixture
async def azure_endpoint(session: AsyncSession, tenant: Tenant) -> TenantEndpoint:
    """テスト用AZURE_OPENAI_CHATエンドポイント（LOCAL_SERVER以外）"""
    e = TenantEndpoint(
        tenant_id=tenant.id,
        type=EndpointType.AZURE_OPENAI_CHAT,
        endpoint_name="Azure",
        endpoint="https://example.openai.azure.com",
        api_key="azure-key",
    )
    session.add(e)
    await session.commit()
    await session.refresh(e)
    return e


def _headers(login_id: str, tenant_id: str) -> dict[str, str]:
    """認証ヘッダーとテナントIDヘッダーを組み立てる。

    Parameters
    ----------
    login_id : str
        ログインID。
    tenant_id : str
        テナントID。

    Returns
    -------
    dict[str, str]
        `Authorization` と `X-Tenant-ID` を含むヘッダー。
    """
    token = create_access_token(login_id, tenant_id)
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": tenant_id}


@pytest.fixture
def admin_headers(admin_user: User, tenant: Tenant) -> dict[str, str]:
    """管理者のリクエスト用ヘッダーを返す。"""
    return _headers(admin_user.login_id, tenant.id)


@pytest.fixture
def user_headers(normal_user: User, tenant: Tenant) -> dict[str, str]:
    """一般ユーザーのリクエスト用ヘッダーを返す。"""
    return _headers(normal_user.login_id, tenant.id)


@pytest.fixture
def other_admin_headers(other_admin_user: User, other_tenant: Tenant) -> dict[str, str]:
    """別テナントの管理者のリクエスト用ヘッダーを返す。"""
    return _headers(other_admin_user.login_id, other_tenant.id)


@pytest.fixture
def client(override_get_session: None) -> AsyncClient:
    """DBセッションを差し替えたテスト用のHTTPクライアントを返す。"""
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


class TestGetEndpoints:
    """GET /api/admin/tenants/{tenantId}/endpoints"""

    async def test_tenant_admin_gets_all_types(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        tenant: Tenant,
        local_server_endpoint: TenantEndpoint,
        azure_endpoint: TenantEndpoint,
    ) -> None:
        """テナント管理者は全タイプのエンドポイントを取得できること"""
        async with client as c:
            response = await c.get(
                f"/api/admin/tenants/{tenant.id}/endpoints", headers=admin_headers
            )

        assert response.status_code == 200
        body = response.json()
        assert len(body) == 2
        assert all("apiKey" not in item for item in body)

    async def test_normal_user_gets_403(
        self, client: AsyncClient, user_headers: dict[str, str], tenant: Tenant
    ) -> None:
        """一般ユーザーは403になること"""
        async with client as c:
            response = await c.get(
                f"/api/admin/tenants/{tenant.id}/endpoints", headers=user_headers
            )

        assert response.status_code == 403

    async def test_path_tenant_mismatch_returns_403(
        self, client: AsyncClient, admin_headers: dict[str, str], other_tenant: Tenant
    ) -> None:
        """パスのtenantIdが自分のテナントと異なる場合403になること"""
        async with client as c:
            response = await c.get(
                f"/api/admin/tenants/{other_tenant.id}/endpoints", headers=admin_headers
            )

        assert response.status_code == 403


class TestGetEndpointsByType:
    """GET /api/admin/tenants/endpoints/{type}"""

    async def test_returns_only_matching_type(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        local_server_endpoint: TenantEndpoint,
        azure_endpoint: TenantEndpoint,
    ) -> None:
        """指定タイプのエンドポイントのみ返ること"""
        async with client as c:
            response = await c.get(
                "/api/admin/tenants/endpoints/AZURE_OPENAI_CHAT", headers=admin_headers
            )

        assert response.status_code == 200
        body = response.json()
        assert len(body) == 1
        assert body[0]["type"] == "AZURE_OPENAI_CHAT"


class TestCreateEndpoint:
    """POST /api/admin/tenants/{tenantId}/endpoints"""

    async def test_creates_local_server_endpoint(
        self, client: AsyncClient, admin_headers: dict[str, str], tenant: Tenant
    ) -> None:
        """LOCAL_SERVERタイプのエンドポイントを作成できること"""
        async with client as c:
            response = await c.post(
                f"/api/admin/tenants/{tenant.id}/endpoints",
                json={
                    "type": "LOCAL_SERVER",
                    "endpointName": "My Local",
                    "endpoint": "http://localhost:9000",
                    "apiKey": "key123",
                },
                headers=admin_headers,
            )

        assert response.status_code == 200
        assert "apiKey" not in response.json()

    async def test_rejects_non_local_server_type(
        self, client: AsyncClient, admin_headers: dict[str, str], tenant: Tenant
    ) -> None:
        """LOCAL_SERVER以外のタイプでの作成は400になること"""
        async with client as c:
            response = await c.post(
                f"/api/admin/tenants/{tenant.id}/endpoints",
                json={
                    "type": "AZURE_OPENAI_CHAT",
                    "endpointName": "Azure",
                    "endpoint": "https://example.openai.azure.com",
                    "apiKey": "key123",
                },
                headers=admin_headers,
            )

        assert response.status_code == 400

    async def test_rejects_invalid_url(
        self, client: AsyncClient, admin_headers: dict[str, str], tenant: Tenant
    ) -> None:
        """URL形式でないendpointは400になること"""
        async with client as c:
            response = await c.post(
                f"/api/admin/tenants/{tenant.id}/endpoints",
                json={
                    "type": "LOCAL_SERVER",
                    "endpointName": "Local",
                    "endpoint": "not-a-url",
                    "apiKey": "key123",
                },
                headers=admin_headers,
            )

        assert response.status_code == 400


class TestUpdateEndpoint:
    """PATCH /api/admin/tenants/{tenantId}/endpoints/{endpointId}"""

    async def test_updates_local_server_endpoint(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        tenant: Tenant,
        local_server_endpoint: TenantEndpoint,
    ) -> None:
        """LOCAL_SERVERエンドポイントを更新できること"""
        async with client as c:
            response = await c.patch(
                f"/api/admin/tenants/{tenant.id}/endpoints/{local_server_endpoint.id}",
                json={"endpointName": "Renamed"},
                headers=admin_headers,
            )

        assert response.status_code == 200
        assert response.json()["endpointName"] == "Renamed"

    async def test_keeps_existing_api_key_when_not_specified(
        self,
        client: AsyncClient,
        session: AsyncSession,
        admin_headers: dict[str, str],
        tenant: Tenant,
        local_server_endpoint: TenantEndpoint,
    ) -> None:
        """apiKeyを指定しない更新では既存の値が保持されること"""
        async with client as c:
            response = await c.patch(
                f"/api/admin/tenants/{tenant.id}/endpoints/{local_server_endpoint.id}",
                json={"endpointName": "Renamed"},
                headers=admin_headers,
            )

        assert response.status_code == 200
        await session.refresh(local_server_endpoint)
        assert local_server_endpoint.api_key == "secret-key"

    async def test_rejects_update_on_non_local_server_endpoint(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        tenant: Tenant,
        azure_endpoint: TenantEndpoint,
    ) -> None:
        """LOCAL_SERVER以外のエンドポイントの更新は400になること"""
        async with client as c:
            response = await c.patch(
                f"/api/admin/tenants/{tenant.id}/endpoints/{azure_endpoint.id}",
                json={"endpointName": "Renamed"},
                headers=admin_headers,
            )

        assert response.status_code == 400

    async def test_rejects_type_change_to_non_local_server(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        tenant: Tenant,
        local_server_endpoint: TenantEndpoint,
    ) -> None:
        """typeをLOCAL_SERVER以外に変更しようとすると400になること"""
        async with client as c:
            response = await c.patch(
                f"/api/admin/tenants/{tenant.id}/endpoints/{local_server_endpoint.id}",
                json={"type": "AZURE_OPENAI_CHAT"},
                headers=admin_headers,
            )

        assert response.status_code == 400

    async def test_update_nonexistent_endpoint_returns_404(
        self, client: AsyncClient, admin_headers: dict[str, str], tenant: Tenant
    ) -> None:
        """存在しないエンドポイントの更新は404になること"""
        async with client as c:
            response = await c.patch(
                f"/api/admin/tenants/{tenant.id}/endpoints/nonexistent",
                json={"endpointName": "Renamed"},
                headers=admin_headers,
            )

        assert response.status_code == 404


class TestDeleteEndpoint:
    """DELETE /api/admin/tenants/{tenantId}/endpoints/{endpointId}"""

    async def test_deletes_local_server_endpoint(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        tenant: Tenant,
        local_server_endpoint: TenantEndpoint,
    ) -> None:
        """LOCAL_SERVERエンドポイントを削除できること"""
        async with client as c:
            response = await c.delete(
                f"/api/admin/tenants/{tenant.id}/endpoints/{local_server_endpoint.id}",
                headers=admin_headers,
            )

        assert response.status_code == 204

    async def test_rejects_delete_on_non_local_server_endpoint(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        tenant: Tenant,
        azure_endpoint: TenantEndpoint,
    ) -> None:
        """LOCAL_SERVER以外のエンドポイントの削除は400になること"""
        async with client as c:
            response = await c.delete(
                f"/api/admin/tenants/{tenant.id}/endpoints/{azure_endpoint.id}",
                headers=admin_headers,
            )

        assert response.status_code == 400

    async def test_delete_nonexistent_endpoint_returns_404(
        self, client: AsyncClient, admin_headers: dict[str, str], tenant: Tenant
    ) -> None:
        """存在しないエンドポイントの削除は404になること"""
        async with client as c:
            response = await c.delete(
                f"/api/admin/tenants/{tenant.id}/endpoints/nonexistent",
                headers=admin_headers,
            )

        assert response.status_code == 404


class TestGetLocalServerEndpoint:
    """GET /api/tenants/endpoints/local/{endpointId}"""

    async def test_admin_gets_local_server_endpoint_with_api_key(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        local_server_endpoint: TenantEndpoint,
    ) -> None:
        """管理者は自テナントのLOCAL_SERVERエンドポイントをapiKey付きで取得できること"""
        async with client as c:
            response = await c.get(
                f"/api/tenants/endpoints/local/{local_server_endpoint.id}",
                headers=admin_headers,
            )

        assert response.status_code == 200
        body = response.json()
        assert body["id"] == local_server_endpoint.id
        assert body["apiKey"] == "secret-key"
        assert body["type"] == "LOCAL_SERVER"

    async def test_returns_404_for_non_local_server_type(
        self,
        client: AsyncClient,
        admin_headers: dict[str, str],
        azure_endpoint: TenantEndpoint,
    ) -> None:
        """LOCAL_SERVER以外のタイプの場合は404になること"""
        async with client as c:
            response = await c.get(
                f"/api/tenants/endpoints/local/{azure_endpoint.id}",
                headers=admin_headers,
            )

        assert response.status_code == 404

    async def test_returns_404_for_nonexistent_endpoint(
        self, client: AsyncClient, admin_headers: dict[str, str]
    ) -> None:
        """存在しないendpointIdの場合は404になること"""
        async with client as c:
            response = await c.get(
                "/api/tenants/endpoints/local/nonexistent-id",
                headers=admin_headers,
            )

        assert response.status_code == 404

    async def test_returns_404_for_other_tenant_endpoint(
        self,
        client: AsyncClient,
        other_admin_headers: dict[str, str],
        local_server_endpoint: TenantEndpoint,
    ) -> None:
        """他テナントの管理者は自テナントに属さないエンドポイントを取得できず404になること"""
        async with client as c:
            response = await c.get(
                f"/api/tenants/endpoints/local/{local_server_endpoint.id}",
                headers=other_admin_headers,
            )

        assert response.status_code == 404

    async def test_normal_user_gets_403(
        self,
        client: AsyncClient,
        user_headers: dict[str, str],
        local_server_endpoint: TenantEndpoint,
    ) -> None:
        """一般ユーザーは403になること"""
        async with client as c:
            response = await c.get(
                f"/api/tenants/endpoints/local/{local_server_endpoint.id}",
                headers=user_headers,
            )

        assert response.status_code == 403
