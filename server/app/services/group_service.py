from collections.abc import Sequence
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.sort import SortOrder
from app.models.group import Group
from app.models.user import User, is_tenant_admin
from app.repositories.group_prompt_template_repository import (
    GroupPromptTemplateRepository,
)
from app.repositories.group_assistant_repository import GroupAssistantRepository
from app.repositories.group_repository import GroupRepository
from app.repositories.group_user_repository import GroupUserRepository
from app.schemas.group import (
    GroupCreateRequest,
    GroupDetailResponse,
    GroupListItemResponse,
    GroupListPageResponse,
    GroupUpdateRequest,
)
from app.services import group_assistants, group_members, group_templates


class GroupService:
    """グループ管理の業務ロジック。"""

    @staticmethod
    async def _assert_can_manage_group(
        group_id: str, tenant_id: str, current_user: User, session: AsyncSession
    ) -> None:
        """テナント管理者、またはグループ内管理者であることを確認する。

        Parameters
        ----------
        group_id : str
            グループID。
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        HTTPException
            いずれの権限も持たない場合 403 を返す。
        """
        if is_tenant_admin(current_user):
            return
        if not await GroupUserRepository.is_group_admin(
            group_id, tenant_id, current_user.id, session
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Access Denied"
            )

    @staticmethod
    async def _get_group_or_404(
        group_id: str, tenant_id: str, session: AsyncSession
    ) -> Group:
        """グループIDとテナントIDでグループを取得する。存在しない場合は404を送出する。

        Parameters
        ----------
        group_id : str
            グループID。
        tenant_id : str
            テナントID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        Group
            Group オブジェクト。

        Raises
        ------
        HTTPException
            グループが存在しない場合 404 を返す。
        """
        group = await GroupRepository.find_by_id_and_tenant_id(
            group_id, tenant_id, session
        )
        if not group:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Group not found"
            )
        return group

    @staticmethod
    def _parse_user_uuid(user_id: str) -> UUID:
        """ユーザーIDをUUIDにパースする。不正な形式の場合は404を送出する。

        Parameters
        ----------
        user_id : str
            パース対象のユーザーID文字列。

        Returns
        -------
        UUID
            パースされたUUID。

        Raises
        ------
        HTTPException
            UUID形式でない場合 404 を返す。
        """
        try:
            return UUID(user_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
            )

    @staticmethod
    def _assert_not_self(target_user_id: UUID, current_user: User) -> None:
        """テナント管理者以外が自分自身を操作しようとしていないか確認する。

        Parameters
        ----------
        target_user_id : UUID
            操作対象のユーザーID。
        current_user : User
            認証済みユーザー。

        Raises
        ------
        HTTPException
            グループ管理者が自分自身を操作しようとした場合 403 を返す。
        """
        if not is_tenant_admin(current_user) and target_user_id == current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Cannot modify self"
            )

    @staticmethod
    async def _to_list_item(
        group: Group,
        session: AsyncSession,
        assistant_map: dict[str, list[tuple[str, str]]],
        template_map: dict[str, list[tuple[str, str]]],
    ) -> GroupListItemResponse:
        """GroupをGroupListItemResponseに変換する（所属ユーザーを結合して取得する）。

        Parameters
        ----------
        group : Group
            変換対象のGroup。
        session : AsyncSession
            非同期DBセッション。
        assistant_map : dict[str, list[tuple[str, str]]]
            グループIDをキーとした (アシスタントID, アシスタント名) 一覧の辞書
            （呼び出し側で対象グループID一覧を一括取得したもの）。
        template_map : dict[str, list[tuple[str, str]]]
            グループIDをキーとした (プロンプトテンプレートID, プロンプトテンプレート名) 一覧の辞書
            （呼び出し側で対象グループID一覧を一括取得したもの）。

        Returns
        -------
        GroupListItemResponse
            グループ一覧の1件分のレスポンス。
        """
        rows = await GroupUserRepository.find_by_group(
            group.id, group.tenant_id, session
        )
        users = [user for _, user in rows]
        admins = [user for group_user, user in rows if group_user.is_admin]
        assistant_pairs = assistant_map.get(group.id, [])
        template_pairs = template_map.get(group.id, [])
        return GroupListItemResponse(
            id=group.id,
            tenantId=group.tenant_id,
            name=group.name,
            users=[str(u.id) for u in users],
            adminUserIds=[str(u.id) for u in admins],
            adminUserNames=[u.name for u in admins],
            userNames=[u.name for u in users],
            assistants=[name for _, name in assistant_pairs],
            assistantIds=[assistant_id for assistant_id, _ in assistant_pairs],
            promptTemplates=[name for _, name in template_pairs],
            promptTemplateIds=[template_id for template_id, _ in template_pairs],
            updatedAt=group.updated_at,
        )

    @staticmethod
    async def _build_link_maps(
        group_ids: list[str], tenant_id: str, session: AsyncSession
    ) -> tuple[dict[str, list[tuple[str, str]]], dict[str, list[tuple[str, str]]]]:
        """グループID一覧に紐づくアシスタント・プロンプトテンプレートのマップをまとめて取得する。

        Parameters
        ----------
        group_ids : list[str]
            対象のグループID一覧。
        tenant_id : str
            テナントID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        tuple[dict[str, list[tuple[str, str]]], dict[str, list[tuple[str, str]]]]
            (アシスタントマップ, プロンプトテンプレートマップ) のタプル。
            それぞれグループIDをキーとした (ID, 名前) 一覧の辞書。
        """
        assistant_map = await GroupAssistantRepository.find_grouped_by_group_ids(
            group_ids, tenant_id, session
        )
        template_map = await GroupPromptTemplateRepository.find_grouped_by_group_ids(
            group_ids, tenant_id, session
        )
        return assistant_map, template_map

    @staticmethod
    async def get_groups(
        tenant_id: str, current_user: User, is_belonged: bool, session: AsyncSession
    ) -> list[GroupListItemResponse]:
        """グループ一覧を取得する（一般ユーザー向け）。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        is_belonged : bool
            Trueならログインユーザーが所属するグループのみ返す。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        list[GroupListItemResponse]
            グループ一覧。
        """
        groups = await GroupRepository.find_all_by_tenant_ordered_by_name(
            tenant_id, session
        )

        if is_belonged:
            belonging_ids = set(
                await GroupUserRepository.find_belonging_group_ids(
                    tenant_id, current_user.id, session
                )
            )
            groups = [g for g in groups if g.id in belonging_ids]

        assistant_map, template_map = await GroupService._build_link_maps(
            [g.id for g in groups], tenant_id, session
        )
        return [
            await GroupService._to_list_item(g, session, assistant_map, template_map)
            for g in groups
        ]

    @staticmethod
    async def list_groups(
        tenant_id: str,
        current_user: User,
        search: str | None,
        sort: Sequence[SortOrder],
        page: int,
        size: int,
        session: AsyncSession,
        *,
        restrict_to_managed: bool,
    ) -> GroupListPageResponse:
        """管理者向けグループ一覧をページネーションで取得する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        search : str | None
            グループ名の部分一致検索文字列。
        sort : Sequence[SortOrder]
            並べ替え指定の並び。
        page : int
            ページ番号（0始まり）。
        size : int
            1ページあたりの件数。
        session : AsyncSession
            非同期DBセッション。
        restrict_to_managed : bool
            Trueの場合、テナント管理者以外は自分が管理するグループのみに絞り込む
            （`GET /api/admin/groups` 用）。Falseの場合は絞り込みなし
            （`GET /api/admin/all-groups` 用、呼び出し側でテナント管理者専用に制限すること）。

        Returns
        -------
        GroupListPageResponse
            ページネーション済みグループ一覧。
        """
        allowed_group_ids = None
        if restrict_to_managed and not is_tenant_admin(current_user):
            allowed_group_ids = await GroupUserRepository.find_admin_group_ids_for_user(
                tenant_id, current_user.id, session
            )

        groups, total = await GroupRepository.find_page(
            tenant_id,
            search,
            allowed_group_ids,
            sort,
            page,
            size,
            session,
        )

        assistant_map, template_map = await GroupService._build_link_maps(
            [g.id for g in groups], tenant_id, session
        )
        return GroupListPageResponse(
            data=[
                await GroupService._to_list_item(
                    g, session, assistant_map, template_map
                )
                for g in groups
            ],
            total=total,
            page=page,
            size=size,
        )

    @staticmethod
    async def get_group_detail(
        group_id: str, tenant_id: str, current_user: User, session: AsyncSession
    ) -> GroupDetailResponse:
        """グループ詳細を取得する。

        Parameters
        ----------
        group_id : str
            グループID。
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        GroupDetailResponse
            グループ詳細。

        Raises
        ------
        HTTPException
            グループが存在しない場合 404、権限がない場合 403 を返す。
        """
        group = await GroupService._get_group_or_404(group_id, tenant_id, session)
        await GroupService._assert_can_manage_group(
            group_id, tenant_id, current_user, session
        )
        return GroupDetailResponse(
            id=group.id,
            name=group.name,
            tenantId=group.tenant_id,
            updatedAt=group.updated_at,
        )

    @staticmethod
    async def create_group(
        req: GroupCreateRequest, tenant_id: str, session: AsyncSession
    ) -> GroupDetailResponse:
        """グループを新規作成する（テナント管理者専用、呼び出し側でロールを検証すること）。

        Parameters
        ----------
        req : GroupCreateRequest
            グループ作成リクエスト。
        tenant_id : str
            テナントID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        GroupDetailResponse
            作成したグループの詳細。

        Raises
        ------
        HTTPException
            グループ名が空の場合 400 を返す。
        """
        if not req.name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="name is required"
            )

        group = Group(tenant_id=tenant_id, name=req.name)
        session.add(group)
        await session.commit()
        await session.refresh(group)
        return GroupDetailResponse(
            id=group.id,
            name=group.name,
            tenantId=group.tenant_id,
            updatedAt=group.updated_at,
        )

    @staticmethod
    async def update_group(
        group_id: str,
        req: GroupUpdateRequest,
        tenant_id: str,
        current_user: User,
        session: AsyncSession,
    ) -> GroupDetailResponse:
        """グループ名を更新する。

        Parameters
        ----------
        group_id : str
            グループID。
        req : GroupUpdateRequest
            グループ更新リクエスト。
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        GroupDetailResponse
            更新後のグループ詳細。

        Raises
        ------
        HTTPException
            グループが存在しない場合 404、権限がない場合 403 を返す。
        """
        group = await GroupService._get_group_or_404(group_id, tenant_id, session)
        await GroupService._assert_can_manage_group(
            group_id, tenant_id, current_user, session
        )

        if req.name is not None:
            group.name = req.name
        session.add(group)
        await session.commit()
        await session.refresh(group)
        return GroupDetailResponse(
            id=group.id,
            name=group.name,
            tenantId=group.tenant_id,
            updatedAt=group.updated_at,
        )

    @staticmethod
    async def delete_group(
        group_id: str, tenant_id: str, session: AsyncSession
    ) -> None:
        """グループを削除する（テナント管理者専用、呼び出し側でロールを検証すること）。存在しない場合は何もしない。

        Parameters
        ----------
        group_id : str
            グループID。
        tenant_id : str
            テナントID。
        session : AsyncSession
            非同期DBセッション。
        """
        group = await GroupRepository.find_by_id_and_tenant_id(
            group_id, tenant_id, session
        )
        if group:
            await GroupRepository.delete(group, session)

    list_group_users = staticmethod(group_members.list_group_users)

    add_group_users = staticmethod(group_members.add_group_users)

    remove_group_user = staticmethod(group_members.remove_group_user)

    update_group_user_role = staticmethod(group_members.update_group_user_role)

    add_group_assistants = staticmethod(group_assistants.add_group_assistants)

    remove_group_assistant = staticmethod(group_assistants.remove_group_assistant)

    list_group_assistants = staticmethod(group_assistants.list_group_assistants)

    add_group_prompt_templates = staticmethod(
        group_templates.add_group_prompt_templates
    )

    remove_group_prompt_template = staticmethod(
        group_templates.remove_group_prompt_template
    )

    list_group_prompt_templates = staticmethod(
        group_templates.list_group_prompt_templates
    )
