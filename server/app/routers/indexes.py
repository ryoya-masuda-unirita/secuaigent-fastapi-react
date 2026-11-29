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
    FeedbackLearningOperationStateResponse,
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
    operation_id: str | None = Query(None, alias="operationId"),
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(require_admin_or_group_admin),
    storage: FileStorage = Depends(get_file_storage),
    session: AsyncSession = Depends(get_session),
) -> Response | FeedbackLearningFileResponse:
    """インデックスへ追加学習用のファイルを登録する。

    `includeFile=true` のときは、学習したファイルの情報を200で返す（移植元 NAW-1415）。
    `operationId` を指定すると、同じ操作IDで一度だけ学習する（移植元 NAW-1419）。
    """
    if operation_id is not None:
        # 移植元は操作ガードを作らずに実行するため完了できない。操作 ID 付きの API と同じ処理に流す
        learned_file = await IndexService.add_learning_operation(
            operation_id,
            index_id,
            x_tenant_id,
            current_user,
            form.feedback_id,
            form.room_id,
            content,
            storage,
            session,
        )
    else:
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


@admin_router.post(
    "/{index_id}/additionalLearning/operations/{operation_id}",
    response_model=FeedbackLearningFileResponse,
)
async def add_additional_learning_operation(
    index_id: str,
    operation_id: str,
    content: UploadFile = File(...),
    form: IndexAdditionalLearningForm = Depends(),
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(require_admin_or_group_admin),
    storage: FileStorage = Depends(get_file_storage),
    session: AsyncSession = Depends(get_session),
) -> FeedbackLearningFileResponse:
    """操作IDを指定して追加学習する。同じ操作IDの有効な結果があればそのファイルを返す。"""
    learned_file = await IndexService.add_learning_operation(
        operation_id,
        index_id,
        x_tenant_id,
        current_user,
        form.feedback_id,
        form.room_id,
        content,
        storage,
        session,
    )
    return FeedbackLearningFileResponse.from_file(learned_file)


@admin_router.get(
    "/{index_id}/additionalLearning/operations/{operation_id}",
    response_model=FeedbackLearningOperationStateResponse,
)
async def get_additional_learning_operation(
    index_id: str,
    operation_id: str,
    feedback_id: str | None = Query(None, alias="feedbackId"),
    room_id: str | None = Query(None, alias="roomId"),
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(require_admin_or_group_admin),
    session: AsyncSession = Depends(get_session),
) -> FeedbackLearningOperationStateResponse:
    """テナント、学習先、対象に一致する追加学習の操作状態を返す。"""
    state = await IndexService.find_learning_operation_state(
        operation_id, index_id, x_tenant_id, current_user, feedback_id, room_id, session
    )
    return FeedbackLearningOperationStateResponse(state=state)  # type: ignore[arg-type]


@admin_router.post(
    "/{index_id}/additionalLearning/operations/{operation_id}/close",
    response_model=FeedbackLearningOperationStateResponse,
)
async def close_additional_learning_operation(
    index_id: str,
    operation_id: str,
    feedback_id: str | None = Query(None, alias="feedbackId"),
    room_id: str | None = Query(None, alias="roomId"),
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(require_admin_or_group_admin),
    storage: FileStorage = Depends(get_file_storage),
    session: AsyncSession = Depends(get_session),
) -> FeedbackLearningOperationStateResponse:
    """終了した追加学習の後片付けをして、同じ操作IDの再実行を止める。"""
    state = await IndexService.close_learning_operation(
        operation_id,
        index_id,
        x_tenant_id,
        current_user,
        feedback_id,
        room_id,
        storage,
        session,
    )
    return FeedbackLearningOperationStateResponse(state=state)  # type: ignore[arg-type]
