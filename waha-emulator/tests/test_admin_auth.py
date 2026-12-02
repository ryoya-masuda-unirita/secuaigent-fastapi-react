"""管理API専用認証のテスト。"""

import pytest

from tests.conftest import ADMIN_AUTH_KEY, API, AUTH_KEY, running_emulator
from waha_emulator.admin.auth import ADMIN_AUTH_HEADER, AUTH_FAILURE_MESSAGE


@pytest.mark.parametrize(
    "path",
    ["/admin/workflows", "/admin/property-catalog", "/admin/service-ids"],
)
async def test_all_admin_routers_require_auth(path: str) -> None:
    """管理用の3ルーターすべてがヘッダーなしを401にすること"""
    async with running_emulator(workflows=[]) as (_, client):
        client.headers.pop(ADMIN_AUTH_HEADER)
        response = await client.get(path)

    assert response.status_code == 401
    assert response.json() == {"detail": AUTH_FAILURE_MESSAGE}


async def test_admin_rejects_wrong_key_without_exposing_secrets() -> None:
    """誤った鍵を401にし、受信値と期待値を応答に含めないこと"""
    wrong_key = "wrong-admin-key-that-must-not-be-returned"
    async with running_emulator(workflows=[]) as (_, client):
        response = await client.get(
            "/admin/workflows", headers={ADMIN_AUTH_HEADER: wrong_key}
        )

    assert response.status_code == 401
    assert wrong_key not in response.text
    assert ADMIN_AUTH_KEY not in response.text


async def test_admin_accepts_correct_key() -> None:
    """正しい管理キーなら従来どおり処理すること"""
    async with running_emulator(workflows=[]) as (_, client):
        response = await client.get("/admin/workflows")

    assert response.status_code == 200
    assert response.json() == []


async def test_servicerun_does_not_require_admin_key() -> None:
    """servicerunは管理キーと分離し、従来のauthkeyだけで動くこと"""
    async with running_emulator() as (_, client):
        client.headers.pop(ADMIN_AUTH_HEADER)
        response = await client.get(f"{API}/startsession", params={"authkey": AUTH_KEY})

    assert response.status_code == 200
    assert response.text


async def test_admin_header_name_is_not_a_bearer_contract() -> None:
    """Authorizationヘッダーでは管理認証を回避できないこと"""
    async with running_emulator(workflows=[]) as (_, client):
        client.headers.pop(ADMIN_AUTH_HEADER)
        response = await client.get(
            "/admin/workflows",
            headers={"Authorization": f"Bearer {ADMIN_AUTH_KEY}"},
        )

    assert response.status_code == 401
