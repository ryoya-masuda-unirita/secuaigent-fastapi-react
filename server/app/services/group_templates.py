"""グループの関連付けを扱う。"""

from collections.abc import Sequence
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.sort import SortOrder
from app.models.user import User
from app.repositories.group_prompt_template_repository import (
    GroupPromptTemplateRepository,
)
from app.repositories.prompt_template_repository import PromptTemplateRepository
from app.schemas.prompt_template import (
    PagedPromptTemplateResponse,
    PromptTemplateResponse,
)


async def add_group_prompt_templates(
    group_id: str,
    tenant_id: str,
    template_ids: list[str],
    current_user: User,
    session: AsyncSession,
) -> None:
    """グループにプロンプトテンプレートを一括追加する。既存所属はスキップする。

    Parameters
    ----------
    group_id : str
        グループID。
    tenant_id : str
        テナントID。
    template_ids : list[str]
        追加対象のプロンプトテンプレートID一覧。
    current_user : User
        認証済みユーザー。
    session : AsyncSession
        非同期DBセッション。

    Raises
    ------
    HTTPException
        template_idsが空の場合400、グループが存在しない場合404、
        権限がない場合403、対象テンプレートが存在しない場合404を返す。
    """
    from app.services.group_service import GroupService

    if not template_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="templateIds is required",
        )

    await GroupService._get_group_or_404(group_id, tenant_id, session)
    await GroupService._assert_can_manage_group(
        group_id, tenant_id, current_user, session
    )

    target_ids = list(dict.fromkeys(template_ids))
    templates = await PromptTemplateRepository.find_by_ids_and_tenant_id(
        target_ids, tenant_id, session
    )
    if len(templates) != len(target_ids):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prompt template not found",
        )

    for template_id in target_ids:
        existing = await GroupPromptTemplateRepository.find_one(
            group_id, tenant_id, template_id, session
        )
        if existing:
            continue
        GroupPromptTemplateRepository.add(group_id, tenant_id, template_id, session)

    await session.commit()


async def remove_group_prompt_template(
    group_id: str,
    tenant_id: str,
    template_id: str,
    current_user: User,
    session: AsyncSession,
) -> None:
    """グループからプロンプトテンプレートを除外する。既に非所属なら何もしない。

    Parameters
    ----------
    group_id : str
        グループID。
    tenant_id : str
        テナントID。
    template_id : str
        除外対象のプロンプトテンプレートID。
    current_user : User
        認証済みユーザー。
    session : AsyncSession
        非同期DBセッション。

    Raises
    ------
    HTTPException
        グループが存在しない場合404、権限がない場合403、
        対象テンプレートが存在しない場合404を返す。
    """
    from app.services.group_service import GroupService

    await GroupService._get_group_or_404(group_id, tenant_id, session)
    await GroupService._assert_can_manage_group(
        group_id, tenant_id, current_user, session
    )

    template = await PromptTemplateRepository.find_by_id_and_tenant_id(
        template_id, tenant_id, session
    )
    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prompt template not found",
        )

    group_prompt_template = await GroupPromptTemplateRepository.find_one(
        group_id, tenant_id, template_id, session
    )
    if group_prompt_template:
        await GroupPromptTemplateRepository.remove(group_prompt_template, session)


async def list_group_prompt_templates(
    group_id: str,
    tenant_id: str,
    current_user: User,
    search: str | None,
    sort: Sequence[SortOrder],
    page: int,
    size: int,
    session: AsyncSession,
) -> PagedPromptTemplateResponse:
    """グループに紐づくプロンプトテンプレート一覧をページネーションで取得する。

    Parameters
    ----------
    group_id : str
        グループID。
    tenant_id : str
        テナントID。
    current_user : User
        認証済みユーザー。
    search : str | None
        テンプレート名・説明の部分一致検索文字列。
    sort : Sequence[SortOrder]
        並べ替え指定の並び。
    page : int
        ページ番号（0始まり）。
    size : int
        1ページあたりの件数。
    session : AsyncSession
        非同期DBセッション。

    Returns
    -------
    PagedPromptTemplateResponse
        ページネーション済みプロンプトテンプレート一覧（各要素にaddedAtを含む）。

    Raises
    ------
    HTTPException
        グループが存在しない場合404、権限がない場合403を返す。
    """
    from app.services.group_service import GroupService

    await GroupService._get_group_or_404(group_id, tenant_id, session)
    await GroupService._assert_can_manage_group(
        group_id, tenant_id, current_user, session
    )

    rows, total = await GroupPromptTemplateRepository.find_page_by_group(
        group_id, tenant_id, search, sort, page, size, session
    )

    template_ids = [template.id for _, template in rows]
    groups_by_template_id = (
        await GroupPromptTemplateRepository.find_groups_grouped_by_template_ids(
            template_ids, tenant_id, session
        )
    )

    content = [
        PromptTemplateResponse(
            id=template.id,
            tenantId=template.tenant_id,
            name=template.name,
            description=template.description,
            systemPrompt=template.system_prompt,
            groups={name for _, name in groups_by_template_id.get(template.id, [])},
            updatedAt=template.updated_at,
            addedAt=group_prompt_template.updated_at,
        )
        for group_prompt_template, template in rows
    ]
    return PagedPromptTemplateResponse(
        content=content, totalElements=total, number=page, size=size
    )
