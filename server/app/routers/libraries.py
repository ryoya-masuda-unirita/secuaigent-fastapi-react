import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.security import get_current_user, get_verified_tenant_id
from app.models.user import User
from app.schemas.library import (
    LibraryPageNumber,
    LibraryPageSize,
    LibraryTitleUpdateRequest,
    LibraryContentResponse,
    LibraryCreateRequest,
    LibraryGetResponse,
    LibraryListItemResponse,
    LibraryAssistantResponse,
    LibraryPageResponse,
    LibrarySearchRequest,
    LibraryUpdateRequest,
    LibraryUpdateResponse,
)
from app.services.library_service import LibraryService

library_router = APIRouter(prefix="/api/libraries", tags=["libraries"])


@library_router.get("")
async def get_libraries(
    page: LibraryPageNumber = 0,
    size: LibraryPageSize = 20,
    title: str | None = Query(default=None),
    createdBy: str | None = Query(default=None),
    excludeCreatedBy: str | None = Query(default=None),
    tagIds: list[uuid.UUID] | None = Query(default=None),
    sortBy: str = Query(default="updatedAt"),
    sortDir: str = Query(default="desc"),
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, LibraryPageResponse]:
    """ライブラリ一覧取得（自身が作成 or 所属グループに共有されたもの）"""
    result = await LibraryService.get_libraries(
        x_tenant_id,
        current_user,
        page,
        size,
        title,
        createdBy,
        excludeCreatedBy,
        tagIds,
        sortBy,
        sortDir,
        session,
    )
    return {"data": result}


@library_router.post("")
async def create_library(
    req: LibraryCreateRequest,
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, LibraryUpdateResponse]:
    """ライブラリスタブ作成（ローカルサーバー生成用のメタデータ）"""
    result = await LibraryService.create_library_stub(
        x_tenant_id, current_user, req.messageId, session
    )
    return {"data": result}


@library_router.post("/search")
async def search_libraries(
    req: LibrarySearchRequest,
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, LibraryPageResponse]:
    """ライブラリ検索（`GET /api/libraries`と同じ条件。検索語・ローカルで一致したIDを本文で受け取る）"""
    result = await LibraryService.get_libraries(
        x_tenant_id,
        current_user,
        req.page,
        req.size,
        req.title,
        req.createdBy,
        req.excludeCreatedBy,
        req.tagIds,
        req.sortBy,
        req.sortDir,
        session,
        req.localLibraryIds,
    )
    return {"data": result}


@library_router.get("/local-title-sources")
async def get_local_title_sources(
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, list[LibraryAssistantResponse]]:
    """ローカルのタイトルの問い合わせ先（見える目印のライブラリのアシスタント）取得"""
    result = await LibraryService.get_local_title_sources(
        x_tenant_id, current_user, session
    )
    return {"data": result}


@library_router.get("/{room_id}/list")
async def get_library_list(
    room_id: str,
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, list[LibraryListItemResponse]]:
    """ルームに紐づくライブラリ一覧取得"""
    result = await LibraryService.get_library_list(
        x_tenant_id, current_user, room_id, session
    )
    return {"data": result}


@library_router.get("/{library_id}", response_model=LibraryGetResponse)
async def get_library(
    library_id: str,
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> LibraryGetResponse:
    """ライブラリ詳細取得"""
    return await LibraryService.get_library(
        x_tenant_id, current_user, library_id, session
    )


@library_router.get("/{library_id}/content", response_model=LibraryContentResponse)
async def get_library_content(
    library_id: str,
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> LibraryContentResponse:
    """ライブラリ本文取得"""
    return await LibraryService.get_library_content(
        x_tenant_id, current_user, library_id, session
    )


@library_router.patch("/{library_id}/title")
async def update_library_title(
    library_id: str,
    req: LibraryTitleUpdateRequest,
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, LibraryUpdateResponse]:
    """ライブラリタイトル更新（タイトルのみ）"""
    result = await LibraryService.update_library_title(
        x_tenant_id, current_user, library_id, req.title, session
    )
    return {"data": result}


@library_router.put("/{library_id}")
async def update_library(
    library_id: str,
    req: LibraryUpdateRequest,
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, LibraryUpdateResponse]:
    """ライブラリ更新（名前・共有グループ・タグ）"""
    result = await LibraryService.update_library(
        x_tenant_id, current_user, library_id, req, session
    )
    return {"data": result}


@library_router.delete("/{library_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_library(
    library_id: str,
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """ライブラリ削除"""
    await LibraryService.delete_library(x_tenant_id, current_user, library_id, session)
