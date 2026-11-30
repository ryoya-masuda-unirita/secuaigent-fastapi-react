"""グループの関連付けを扱う。"""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.credit_quota import (
    resolve_active_billing_period,
    validate_total_credits_sort,
)
from app.core.sort import SortOrder
from app.models.user import User
from app.repositories.group_user_repository import GroupUserRepository
from app.repositories.token_usage_repository import TokenUsageRepository
from app.repositories.user_repository import UserRepository
from app.schemas.group import (
    GroupMemberUserResponse,
    PagedGroupMemberResponse,
)


async def list_group_users(
    group_id: str,
    tenant_id: str,
    current_user: User,
    search: str | None,
    role: str | None,
    sort: Sequence[SortOrder],
    page: int,
    size: int,
    session: AsyncSession,
    *,
    include_usage: bool = False,
) -> PagedGroupMemberResponse:
    """グループ所属ユーザー一覧をページネーションで取得する。

    NAW-1172: `include_usage=True`の場合、有効な請求期間内の`totalCredits`
    （クレジット利用量合計）をレスポンスに付与する。`sort=totalCredits`は
    `include_usage=True`の場合のみ許可され、有効な請求期間が存在する場合に限り
    DBクエリでその合計値によりソートする。

    Parameters
    ----------
    group_id : str
        グループID。
    tenant_id : str
        テナントID。
    current_user : User
        認証済みユーザー。
    search : str | None
        ユーザー名・loginIdの部分一致検索文字列。
    role : str | None
        グループ内ロールでの絞り込み（"ADMIN"または"USER"。大文字小文字を
        区別しない。未知の値なら0件）。
    sort : Sequence[SortOrder]
        並べ替え指定の並び（`totalCredits`を含められる）。
    page : int
        ページ番号（0始まり）。
    size : int
        1ページあたりの件数。
    session : AsyncSession
        非同期DBセッション。
    include_usage : bool
        Trueの場合、請求期間内のtotalCreditsをレスポンスに含める。

    Returns
    -------
    PagedGroupMemberResponse
        ページネーション済み所属ユーザー一覧。

    Raises
    ------
    HTTPException
        グループが存在しない場合404、権限がない場合403、
        `sort=totalCredits`指定時に`include_usage=False`の場合400を返す。
    """
    from app.services.group_service import GroupService

    validate_total_credits_sort(sort, include_usage)

    await GroupService._get_group_or_404(group_id, tenant_id, session)
    await GroupService._assert_can_manage_group(
        group_id, tenant_id, current_user, session
    )

    billing_period = (
        await resolve_active_billing_period(tenant_id, session)
        if include_usage
        else None
    )
    # period_from・period_toは常に両方Noneか両方datetimeのペアなので、
    # タプルとして一括で保持しmypy上もペアで narrow されるようにする。
    period: tuple[datetime, datetime] | None = (
        (billing_period[2], billing_period[3]) if billing_period is not None else None
    )

    rows, total = await GroupUserRepository.find_page_by_group(
        group_id,
        tenant_id,
        search,
        role,
        sort,
        page,
        size,
        session,
        billing_period=period,
    )

    totals: dict[UUID, int] = {}
    if include_usage and period is not None:
        period_from, period_to = period
        totals = await TokenUsageRepository.sum_total_credits_by_user_ids(
            tenant_id, period_from, period_to, [u.id for _, u in rows], session
        )

    content = [
        GroupMemberUserResponse(
            userId=str(u.id),
            name=u.name,
            role=u.role.value,
            groupAdmin=gu.is_admin,
            updatedAt=gu.updated_at,
            totalCredits=(
                totals.get(u.id, 0) if include_usage and period is not None else None
            ),
        )
        for gu, u in rows
    ]
    return PagedGroupMemberResponse(
        content=content, totalElements=total, number=page, size=size
    )


async def add_group_users(
    group_id: str,
    tenant_id: str,
    user_ids: list[str],
    current_user: User,
    session: AsyncSession,
) -> None:
    """グループにユーザーを一括追加する。既存所属はスキップする。

    Parameters
    ----------
    group_id : str
        グループID。
    tenant_id : str
        テナントID。
    user_ids : list[str]
        追加対象のユーザーID一覧。
    current_user : User
        認証済みユーザー。
    session : AsyncSession
        非同期DBセッション。

    Raises
    ------
    HTTPException
        user_idsが空の場合400、グループが存在しない場合404、
        権限がない場合403、対象ユーザーが存在しない場合404を返す。
    """
    from app.services.group_service import GroupService

    if not user_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="userIds is required"
        )

    await GroupService._get_group_or_404(group_id, tenant_id, session)
    await GroupService._assert_can_manage_group(
        group_id, tenant_id, current_user, session
    )

    for raw_id in set(user_ids):
        target_uuid = GroupService._parse_user_uuid(raw_id)

        user = await UserRepository.find_by_id_and_tenant_id(
            target_uuid, tenant_id, session
        )
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
            )

        existing = await GroupUserRepository.find_one(
            group_id, tenant_id, target_uuid, session
        )
        if existing:
            continue
        GroupUserRepository.add(group_id, tenant_id, target_uuid, session)

    await session.commit()


async def remove_group_user(
    group_id: str,
    tenant_id: str,
    target_user_id: str,
    current_user: User,
    session: AsyncSession,
) -> None:
    """グループからユーザーを除外する。既に非所属なら何もしない。

    Parameters
    ----------
    group_id : str
        グループID。
    tenant_id : str
        テナントID。
    target_user_id : str
        除外対象のユーザーID。
    current_user : User
        認証済みユーザー。
    session : AsyncSession
        非同期DBセッション。

    Raises
    ------
    HTTPException
        グループが存在しない場合404、権限がない場合403、
        グループ管理者が自分自身を除外しようとした場合403を返す。
    """
    from app.services.group_service import GroupService

    await GroupService._get_group_or_404(group_id, tenant_id, session)
    await GroupService._assert_can_manage_group(
        group_id, tenant_id, current_user, session
    )

    target_uuid = GroupService._parse_user_uuid(target_user_id)
    GroupService._assert_not_self(target_uuid, current_user)

    group_user = await GroupUserRepository.find_one(
        group_id, tenant_id, target_uuid, session
    )
    if group_user:
        await GroupUserRepository.remove(group_user, session)


async def update_group_user_role(
    group_id: str,
    tenant_id: str,
    target_user_id: str,
    group_admin: bool,
    current_user: User,
    session: AsyncSession,
) -> None:
    """グループ内管理者フラグを更新する。

    Parameters
    ----------
    group_id : str
        グループID。
    tenant_id : str
        テナントID。
    target_user_id : str
        対象ユーザーID。
    group_admin : bool
        更新後のグループ内管理者フラグ。
    current_user : User
        認証済みユーザー。
    session : AsyncSession
        非同期DBセッション。

    Raises
    ------
    HTTPException
        グループが存在しない場合404、対象ユーザーが非所属の場合404、
        権限がない場合403、グループ管理者が自分自身のロールを変更しようとした場合403を返す。
    """
    from app.services.group_service import GroupService

    await GroupService._get_group_or_404(group_id, tenant_id, session)
    await GroupService._assert_can_manage_group(
        group_id, tenant_id, current_user, session
    )

    target_uuid = GroupService._parse_user_uuid(target_user_id)
    GroupService._assert_not_self(target_uuid, current_user)

    group_user = await GroupUserRepository.find_one(
        group_id, tenant_id, target_uuid, session
    )
    if not group_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found in group"
        )

    group_user.is_admin = group_admin
    session.add(group_user)
    await session.commit()
