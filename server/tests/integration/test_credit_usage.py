from datetime import datetime, timedelta, timezone

import pytest

from app.core.security import create_access_token
from app.models.plan import Plan
from app.models.subscription import Subscription, SubscriptionStatus
from app.models.tenant import Tenant
from app.models.user import User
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
async def credit_usage_tenant(session: AsyncSession) -> Tenant:
    """クレジット使用状況テスト用のテナントを登録して返す。"""
    return await create_tenant(
        session, "tenant-credit-usage-test", max_usage_based_credits_per_month=500
    )


@pytest.fixture
async def credit_usage_user(session: AsyncSession, credit_usage_tenant: Tenant) -> User:
    """クレジット使用状況テスト用の一般ユーザーを登録して返す。"""
    return await create_user(
        session, credit_usage_tenant.id, "credit-usage-user", "Credit Usage User"
    )


@pytest.fixture
async def other_user(session: AsyncSession, credit_usage_tenant: Tenant) -> User:
    """同一テナントに属する別の一般ユーザーを登録して返す。"""
    return await create_user(
        session,
        credit_usage_tenant.id,
        "credit-usage-other-user",
        "Credit Usage Other User",
    )


@pytest.fixture
def credit_usage_headers(
    credit_usage_user: User, credit_usage_tenant: Tenant
) -> dict[str, str]:
    """クレジット使用状況テスト用ユーザーのリクエスト用ヘッダーを返す。"""
    return auth_headers(credit_usage_user.login_id, credit_usage_tenant.id)


@pytest.fixture
async def credit_usage_plan(session: AsyncSession) -> Plan:
    """クレジット使用状況テスト用のプランを登録して返す。"""
    return await create_plan(session, "plan-credit-usage-test")


class TestCreditUsageRouter:
    """クレジット使用状況APIのテスト。"""

    class TestGetMyCreditUsage:
        """自分のクレジット使用状況取得APIのテスト。"""

        async def test_get_my_credit_usage_with_active_subscription(
            self,
            client: AsyncClient,
            session: AsyncSession,
            credit_usage_tenant: Tenant,
            credit_usage_plan: Plan,
            credit_usage_user: User,
            other_user: User,
            credit_usage_headers: dict[str, str],
        ) -> None:
            """有効サブスクリプションと自分の利用実績がある場合、totalCredits等が正しく返ること"""
            await create_active_subscription(
                session, credit_usage_tenant.id, credit_usage_plan.id
            )
            session.add(
                build_token_usage(
                    credit_usage_tenant.id,
                    credit_usage_user.id,
                    input_credits=10,
                    output_credits=20,
                    embedding_credits=5,
                )
            )
            # 他人の利用実績は集計に含めない
            session.add(
                build_token_usage(
                    credit_usage_tenant.id, other_user.id, input_credits=1000
                )
            )
            await session.commit()

            async with client as ac:
                response = await ac.get(
                    "/api/credit-usage/me", headers=credit_usage_headers
                )

            assert response.status_code == 200
            body = response.json()
            assert body["totalCredits"] == 35
            assert "periodFrom" in body
            assert "periodTo" in body
            assert "nextBillingResetAt" in body

        async def test_get_my_credit_usage_without_active_subscription(
            self, client: AsyncClient, credit_usage_headers: dict[str, str]
        ) -> None:
            """有効サブスクリプションがない場合、空の{}が返ること"""
            async with client as ac:
                response = await ac.get(
                    "/api/credit-usage/me", headers=credit_usage_headers
                )

            assert response.status_code == 200
            assert response.json() == {}

        async def test_get_my_credit_usage_without_tenant_header(
            self, client: AsyncClient, credit_usage_user: User
        ) -> None:
            """X-Tenant-ID未指定でエラーになること"""
            token = create_access_token(
                credit_usage_user.login_id, credit_usage_user.tenant_id
            )
            async with client as ac:
                response = await ac.get(
                    "/api/credit-usage/me",
                    headers={"Authorization": f"Bearer {token}"},
                )

            assert response.status_code == 400

        async def test_get_my_credit_usage_without_authentication(
            self, client: AsyncClient, credit_usage_tenant: Tenant
        ) -> None:
            """未認証で401になること"""
            async with client as ac:
                response = await ac.get(
                    "/api/credit-usage/me",
                    headers={"X-Tenant-ID": credit_usage_tenant.id},
                )

            assert response.status_code == 401

    class TestGetWorkspaceCreditUsage:
        """ワークスペースのクレジット使用状況取得APIのテスト。"""

        async def test_get_workspace_credit_usage_with_active_subscription(
            self,
            client: AsyncClient,
            session: AsyncSession,
            credit_usage_tenant: Tenant,
            credit_usage_plan: Plan,
            credit_usage_user: User,
            other_user: User,
            credit_usage_headers: dict[str, str],
        ) -> None:
            """有効サブスクリプションがある場合、テナント全体のtotalCreditsとcreditLimitが正しく返ること"""
            await create_active_subscription(
                session, credit_usage_tenant.id, credit_usage_plan.id
            )
            session.add(
                build_token_usage(
                    credit_usage_tenant.id, credit_usage_user.id, input_credits=10
                )
            )
            session.add(
                build_token_usage(
                    credit_usage_tenant.id, other_user.id, input_credits=20
                )
            )
            await session.commit()

            async with client as ac:
                response = await ac.get(
                    "/api/credit-usage/workspace", headers=credit_usage_headers
                )

            assert response.status_code == 200
            body = response.json()
            assert body["totalCredits"] == 30
            # plan.max_credits_per_month(1000) + tenant.max_usage_based_credits_per_month(500)
            assert body["creditLimit"] == 1500

        async def test_get_workspace_credit_usage_credit_limit_omitted_when_plan_limit_is_null(
            self,
            client: AsyncClient,
            session: AsyncSession,
            credit_usage_tenant: Tenant,
            credit_usage_headers: dict[str, str],
        ) -> None:
            """Plan.maxCreditsPerMonthがNULLの場合、creditLimitがレスポンスに含まれないこと"""
            plan = Plan(
                id="plan-null-limit",
                name="Unlimited",
                max_users=10,
                max_credits_per_month=None,
            )
            session.add(plan)
            await session.commit()
            await session.refresh(plan)
            await create_active_subscription(session, credit_usage_tenant.id, plan.id)

            async with client as ac:
                response = await ac.get(
                    "/api/credit-usage/workspace", headers=credit_usage_headers
                )

            assert response.status_code == 200
            body = response.json()
            assert "creditLimit" not in body

        async def test_get_workspace_credit_usage_without_active_subscription(
            self, client: AsyncClient, credit_usage_headers: dict[str, str]
        ) -> None:
            """有効サブスクリプションがない場合、空の{}が返ること"""
            async with client as ac:
                response = await ac.get(
                    "/api/credit-usage/workspace", headers=credit_usage_headers
                )

            assert response.status_code == 200
            assert response.json() == {}

        async def test_get_workspace_credit_usage_expired_subscription_is_treated_as_inactive(
            self,
            client: AsyncClient,
            session: AsyncSession,
            credit_usage_tenant: Tenant,
            credit_usage_plan: Plan,
            credit_usage_headers: dict[str, str],
        ) -> None:
            """end_dateが過去のサブスクリプションは有効として扱われず空レスポンスになること"""
            today_utc = datetime.now(timezone.utc).date()
            subscription = Subscription(
                tenant_id=credit_usage_tenant.id,
                plan_id=credit_usage_plan.id,
                status=SubscriptionStatus.ACTIVE,
                start_date=today_utc - timedelta(days=60),
                end_date=today_utc - timedelta(days=1),
            )
            session.add(subscription)
            await session.commit()

            async with client as ac:
                response = await ac.get(
                    "/api/credit-usage/workspace", headers=credit_usage_headers
                )

            assert response.status_code == 200
            assert response.json() == {}
