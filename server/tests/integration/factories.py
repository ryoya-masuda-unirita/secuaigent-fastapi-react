"""integration テストで DB に入れるデータを作る関数。

テナント・ユーザー・認証ヘッダー・プラン・サブスクリプション・利用量を、テストファイルごとに
書き写さずに済むよう、ここにまとめる。ファイルごとに違う値（ID・名前・上限）は引数で渡す。
"""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models.plan import Plan
from app.models.subscription import Subscription, SubscriptionStatus
from app.models.tenant import Tenant
from app.models.token_usage import TokenUsage
from app.models.user import User, UserRole

# 上限到達のテストで使うプランの月間クレジット上限
QUOTA_PLAN_CREDITS = 100
# プランの既定の月間クレジット上限（上限に届かない利用量のテストで使う）
DEFAULT_PLAN_CREDITS = 1000
_PLAN_NAME = "Standard"
_PLAN_MAX_USERS = 10
# 利用量のテストデータのモデルとトークン数。集計はクレジットで行うため、値は何でもよい
_TOKEN_USAGE_MODEL = "gpt-4"
_TOKEN_USAGE_TOKENS = 100


def auth_headers(login_id: str, tenant_id: str) -> dict[str, str]:
    """認証ヘッダーとテナントIDヘッダーを作る。

    Parameters
    ----------
    login_id : str
        アクセストークンの対象ユーザーのログインID。
    tenant_id : str
        テナントID。トークンと `X-Tenant-ID` ヘッダーの両方に使う。

    Returns
    -------
    dict[str, str]
        `Authorization` と `X-Tenant-ID` を持つヘッダー。
    """
    token = create_access_token(login_id, tenant_id)
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": tenant_id}


def build_tenant(
    tenant_id: str,
    *,
    name: str | None = None,
    max_usage_based_credits_per_month: int = 0,
) -> Tenant:
    """標準のパスワードポリシーを持つテナントを作る（DB には入れない）。

    Parameters
    ----------
    tenant_id : str
        テナントID。
    name : str | None
        テナント名。省略するとテナントIDと同じにする。
    max_usage_based_credits_per_month : int
        従量課金の月間クレジット上限。既定の 0 はモデルの既定と同じ。

    Returns
    -------
    Tenant
        テスト用のテナント。
    """
    return Tenant(
        id=tenant_id,
        name=tenant_id if name is None else name,
        owner="admin",
        max_usage_based_credits_per_month=max_usage_based_credits_per_month,
        pw_policy_min_length=8,
        pw_policy_use_uppercase=True,
        pw_policy_use_lowercase=True,
        pw_policy_use_digits=True,
        pw_policy_use_symbols=True,
        pw_policy_valid_symbols="!@#$",
        pw_validity_period_days=90,
        pw_histories_limit=3,
    )


async def create_tenant(
    session: AsyncSession,
    tenant_id: str,
    *,
    name: str | None = None,
    max_usage_based_credits_per_month: int = 0,
) -> Tenant:
    """標準のパスワードポリシーを持つテナントを DB に入れる。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    tenant_id : str
        テナントID。
    name : str | None
        テナント名。省略するとテナントIDと同じにする。
    max_usage_based_credits_per_month : int
        従量課金の月間クレジット上限。

    Returns
    -------
    Tenant
        コミット済みのテナント。
    """
    tenant = build_tenant(
        tenant_id,
        name=name,
        max_usage_based_credits_per_month=max_usage_based_credits_per_month,
    )
    session.add(tenant)
    await session.commit()
    await session.refresh(tenant)
    return tenant


def build_user(
    tenant_id: str,
    login_id: str,
    name: str | None = None,
    role: UserRole = UserRole.USER,
    *,
    user_id: UUID | None = None,
) -> User:
    """パスワードの再設定が要らないユーザーを作る（DB には入れない）。

    Parameters
    ----------
    tenant_id : str
        所属するテナントのID。
    login_id : str
        ログインID。
    name : str | None
        表示名。省略するとログインIDと同じにする。
    role : UserRole
        ロール。
    user_id : UUID | None
        ユーザーID。省略すると新しく採番する。

    Returns
    -------
    User
        テスト用のユーザー。
    """
    return User(
        id=uuid4() if user_id is None else user_id,
        tenant_id=tenant_id,
        login_id=login_id,
        name=login_id if name is None else name,
        role=role,
        is_required_password_reset=False,
    )


async def create_user(
    session: AsyncSession,
    tenant_id: str,
    login_id: str,
    name: str | None = None,
    role: UserRole = UserRole.USER,
    *,
    user_id: UUID | None = None,
) -> User:
    """パスワードの再設定が要らないユーザーを DB に入れる。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    tenant_id : str
        所属するテナントのID。
    login_id : str
        ログインID。
    name : str | None
        表示名。省略するとログインIDと同じにする。
    role : UserRole
        ロール。
    user_id : UUID | None
        ユーザーID。省略すると新しく採番する。

    Returns
    -------
    User
        コミット済みのユーザー。
    """
    user = build_user(tenant_id, login_id, name, role, user_id=user_id)
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def create_plan(
    session: AsyncSession,
    plan_id: str,
    max_credits_per_month: int = DEFAULT_PLAN_CREDITS,
) -> Plan:
    """月間クレジット上限を持つプランを DB に入れる。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    plan_id : str
        プランID。
    max_credits_per_month : int
        月間クレジット上限。

    Returns
    -------
    Plan
        コミット済みのプラン。
    """
    plan = Plan(
        id=plan_id,
        name=_PLAN_NAME,
        max_users=_PLAN_MAX_USERS,
        max_credits_per_month=max_credits_per_month,
    )
    session.add(plan)
    await session.commit()
    await session.refresh(plan)
    return plan


async def create_active_subscription(
    session: AsyncSession, tenant_id: str, plan_id: str
) -> Subscription:
    """今日（UTC）から有効な（終了日のない）サブスクリプションを DB に入れる。

    請求期間を決める処理は UTC の日付で判定するため、開始日も UTC の日付で作る
    （ローカルの日付で作ると、UTC と日付が違う時間帯に有効な契約として扱われない）。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    tenant_id : str
        テナントID。
    plan_id : str
        プランID。

    Returns
    -------
    Subscription
        コミット済みのサブスクリプション。
    """
    subscription = Subscription(
        tenant_id=tenant_id,
        plan_id=plan_id,
        status=SubscriptionStatus.ACTIVE,
        start_date=datetime.now(timezone.utc).date(),
        end_date=None,
    )
    session.add(subscription)
    await session.commit()
    await session.refresh(subscription)
    return subscription


def build_token_usage(
    tenant_id: str,
    user_id: UUID | None = None,
    *,
    input_credits: int = 0,
    output_credits: int = 0,
    embedding_credits: int = 0,
) -> TokenUsage:
    """現在時刻のトークン使用量を作る（DB には入れない）。

    Parameters
    ----------
    tenant_id : str
        テナントID。
    user_id : UUID | None
        ユーザーID。省略するとユーザーに結びつかない使用量にする。
    input_credits : int
        入力のクレジット。
    output_credits : int
        出力のクレジット。
    embedding_credits : int
        埋め込みのクレジット。

    Returns
    -------
    TokenUsage
        テスト用のトークン使用量。
    """
    return TokenUsage(
        tenant_id=tenant_id,
        user_id=user_id,
        model=_TOKEN_USAGE_MODEL,
        input_tokens=_TOKEN_USAGE_TOKENS,
        output_tokens=_TOKEN_USAGE_TOKENS,
        input_credits=input_credits,
        output_credits=output_credits,
        embedding_credits=embedding_credits,
        created_at=datetime.now(timezone.utc),
    )


async def exceed_credit_quota(
    session: AsyncSession, tenant_id: str, plan: Plan | None = None
) -> None:
    """プランの月間クレジットを使い切った状態にする。

    有効なサブスクリプションと、上限ちょうどの利用量を入れる。上限到達で 429 を返す
    API のテストで使う。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    tenant_id : str
        テナントID。
    plan : Plan | None
        使い切るプラン。省略すると `plan-quota-{tenant_id}`（上限 `QUOTA_PLAN_CREDITS`）を作る。

    Raises
    ------
    ValueError
        プランに月間クレジット上限がない場合。
    """
    if plan is None:
        plan = await create_plan(session, f"plan-quota-{tenant_id}", QUOTA_PLAN_CREDITS)
    if plan.max_credits_per_month is None:
        raise ValueError("上限のないプランは使い切れない")
    await create_active_subscription(session, tenant_id, plan.id)
    session.add(build_token_usage(tenant_id, input_credits=plan.max_credits_per_month))
    await session.commit()
