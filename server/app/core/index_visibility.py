"""フォルダ（インデックス）の可視性の判定。

`IndexService` とフィードバック学習ファイルのサービスの両方が使うため、
サービス間の呼び出しを避けて `core/` に置く。
"""

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.index import Index
from app.models.user import User, is_tenant_admin
from app.repositories.assistant_repository import AssistantRepository
from app.repositories.group_assistant_repository import GroupAssistantRepository
from app.repositories.group_user_repository import GroupUserRepository
from app.repositories.index_repository import IndexRepository

INDEX_NOT_FOUND_MESSAGE = "インデックスが存在しません。"


async def resolve_visibility_scope(
    tenant_id: str, current_user: User, session: AsyncSession
) -> tuple[list[str] | None, list[str] | None]:
    """一覧・詳細取得の可視性スコープを解決する。

    移植元（Spring Boot）の`IndexService.getIndexes`相当。テナント管理者、または
    いずれの管理グループも持たない一般ユーザーの場合は絞り込みなし（`None, None`）を返す
    （移植元の「グループ管理者でなければ全件」という挙動をそのまま踏襲する）。
    グループ管理者（テナント管理者でない）の場合は、自分の管理グループのアシスタントが
    使用しているインデックスID一覧と、管理グループID一覧を返す。

    Parameters
    ----------
    tenant_id : str
        テナントID。
    current_user : User
        認証済みユーザー。
    session : AsyncSession
        非同期DBセッション。

    Returns
    -------
    tuple[list[str] | None, list[str] | None]
        (許可インデックスID一覧, 許可グループID一覧) のタプル。絞り込み不要な場合は両方None。
    """
    if is_tenant_admin(current_user):
        return None, None

    admin_group_ids = await GroupUserRepository.find_admin_group_ids_for_user(
        tenant_id, current_user.id, session
    )
    if not admin_group_ids:
        return None, None

    assistant_ids = await GroupAssistantRepository.find_assistant_ids_by_group_ids(
        admin_group_ids, tenant_id, session
    )
    allowed_index_ids = await AssistantRepository.find_distinct_index_ids_by_ids(
        assistant_ids, tenant_id, session
    )
    return allowed_index_ids, admin_group_ids


async def ensure_visible(
    index: Index, tenant_id: str, current_user: User, session: AsyncSession
) -> None:
    """インデックスがログインユーザーの可視範囲内かを検証する。

    一覧取得と同じ可視性ロジック（`resolve_visibility_scope`）を再利用し、
    取得・更新・削除のいずれについても、グループ管理者が自分の管理範囲外の
    インデックスを操作できないようにする（見えないインデックスは存在しないものとして404）。

    Parameters
    ----------
    index : Index
        検証対象のインデックス。
    tenant_id : str
        テナントID。
    current_user : User
        認証済みユーザー。
    session : AsyncSession
        非同期DBセッション。

    Raises
    ------
    HTTPException
        可視範囲外の場合404を返す。
    """
    if is_tenant_admin(current_user):
        return

    allowed_index_ids, allowed_group_ids = await resolve_visibility_scope(
        tenant_id, current_user, session
    )
    if allowed_index_ids is None and allowed_group_ids is None:
        return

    group_ids_by_index_id = await IndexRepository.find_group_ids_grouped_by_index_ids(
        [index.id], tenant_id, session
    )
    visible = index.id in (allowed_index_ids or []) or bool(
        set(group_ids_by_index_id.get(index.id, [])) & set(allowed_group_ids or [])
    )
    if not visible:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=INDEX_NOT_FOUND_MESSAGE
        )
