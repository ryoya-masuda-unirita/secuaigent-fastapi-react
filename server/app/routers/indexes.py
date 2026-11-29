from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.file_storage import FileStorage, get_file_storage
from app.core.security import get_verified_tenant_id, require_admin_or_group_admin
from app.core.sort import SortOrder, sort_query
from app.models.user import User
from app.schemas.feedback_learning_file import FeedbackLearningFileResponse
from app.schemas.index import (
    IndexAdditionalLearningForm,
    IndexRequest,
    IndexResponse,
    PagedIndexResponse,
)
from app.services.index_service import IndexService

admin_router = APIRouter(prefix="/api/admin/indexes", tags=["admin-indexes"])


@admin_router.get("", response_model=PagedIndexResponse)
async def get_indexes(
    group_id: str | None = Query(None, alias="groupId"),
    search_text: str | None = Query(None, alias="searchText"),
    page: int = Query(0, ge=0),
    size: int = Query(20, ge=1, le=1000),
    sort: list[SortOrder] = Depends(sort_query("updatedAt,desc")),
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(require_admin_or_group_admin),
    session: AsyncSession = Depends(get_session),
) -> PagedIndexResponse:
    """インデックス一覧取得（グループ管理者は自分の管理範囲のみに絞り込まれる）"""
    return await IndexService.list_indexes(
        x_tenant_id,
        current_user,
        group_id,
        search_text,
        sort,
        page,
        size,
        session,
    )


@admin_router.get("/{index_id}", response_model=IndexResponse)
async def get_index_by_id(
    index_id: str,
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(require_admin_or_group_admin),
    session: AsyncSession = Depends(get_session),
) -> IndexResponse:
    """インデックス詳細取得"""
    return await IndexService.get_index(index_id, x_tenant_id, current_user, session)


@admin_router.post("", response_model=IndexResponse)
async def create_index(
    req: IndexRequest,
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(require_admin_or_group_admin),
    session: AsyncSession = Depends(get_session),
) -> IndexResponse:
    """インデックス作成"""
    return await IndexService.create_index(x_tenant_id, req, session)


@admin_router.patch("/{index_id}", response_model=IndexResponse)
async def update_index(
    index_id: str,
    req: IndexRequest,
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(require_admin_or_group_admin),
    session: AsyncSession = Depends(get_session),
) -> IndexResponse:
    """インデックス更新（全フィールド置換）"""
    return await IndexService.update_index(
        index_id, x_tenant_id, req, current_user, session
    )


@admin_router.delete("/{index_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_index(
    index_id: str,
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(require_admin_or_group_admin),
    storage: FileStorage = Depends(get_file_storage),
    session: AsyncSession = Depends(get_session),
) -> None:
    """インデックス削除（中のファイルのストレージ上の実体も削除する）"""
    await IndexService.delete_index(
        index_id, x_tenant_id, current_user, storage, session
    )


@admin_router.post("/{index_id}/sync", status_code=status.HTTP_204_NO_CONTENT)
async def sync_index(
    index_id: str,
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(require_admin_or_group_admin),
) -> None:
    """インデックス同期（SAAS環境では未対応のためスタブ）"""
    IndexService.sync_index()


@admin_router.post(
    "/{index_id}/additionalLearning",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
    responses={200: {"model": FeedbackLearningFileResponse}},
)
async def add_additional_learning(
    index_id: str,
    content: UploadFile = File(...),
    form: IndexAdditionalLearningForm = Depends(),
    include_file: bool = Query(False, alias="includeFile"),
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(require_admin_or_group_admin),
    storage: FileStorage = Depends(get_file_storage),
    session: AsyncSession = Depends(get_session),
) -> Response | FeedbackLearningFileResponse:
    """インデックスへ追加学習用のファイルを登録する。

    `includeFile=true` のときは、学習したファイルの情報を200で返す（移植元 NAW-1415）。
    """
    learned_file = await IndexService.additional_learning(
        index_id,
        x_tenant_id,
        current_user,
        form.feedback_id,
        form.room_id,
        content,
        storage,
        session,
    )
    if include_file:
        return JSONResponse(
            FeedbackLearningFileResponse.from_file(learned_file).model_dump(mode="json")
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
