from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.file_storage import FileStorage, get_file_storage
from app.core.security import get_verified_tenant_id, require_admin_or_group_admin
from app.models.user import User
from app.schemas.feedback_learning_file import (
    FeedbackLearningFileResponse,
    LocalFeedbackLearningFileRequest,
)
from app.services.feedback_learning_file_service import FeedbackLearningFileService

admin_router = APIRouter(
    prefix="/api/admin/feedback-learning-files", tags=["feedback-learning-files"]
)


@admin_router.get("", response_model=list[FeedbackLearningFileResponse])
async def get_cloud_files(
    feedback_id: str | None = Query(None, alias="feedbackId"),
    room_id: str | None = Query(None, alias="roomId"),
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(require_admin_or_group_admin),
    session: AsyncSession = Depends(get_session),
) -> list[FeedbackLearningFileResponse]:
    """対象に紐づくクラウド学習ファイルの一覧を取得する（移植元 `getCloudFiles`）。"""
    return await FeedbackLearningFileService.find_cloud_files(
        feedback_id, room_id, x_tenant_id, current_user, session
    )


@admin_router.delete("/{index_id}/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_cloud_file(
    index_id: str,
    file_id: str,
    feedback_id: str | None = Query(None, alias="feedbackId"),
    room_id: str | None = Query(None, alias="roomId"),
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(require_admin_or_group_admin),
    storage: FileStorage = Depends(get_file_storage),
    session: AsyncSession = Depends(get_session),
) -> None:
    """対象とフォルダを照合してクラウド学習ファイルを削除する（移植元 `deleteCloudFile`）。"""
    await FeedbackLearningFileService.delete_cloud_file(
        index_id,
        file_id,
        feedback_id,
        room_id,
        x_tenant_id,
        current_user,
        storage,
        session,
    )


@admin_router.put("/{index_id}/{file_id}/local", status_code=status.HTTP_204_NO_CONTENT)
async def record_local_file(
    index_id: str,
    file_id: str,
    request: LocalFeedbackLearningFileRequest,
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(require_admin_or_group_admin),
    session: AsyncSession = Depends(get_session),
) -> None:
    """ローカル学習ファイルの参照を記録する（移植元 `recordLocalFile`）。"""
    await FeedbackLearningFileService.record_local_file(
        index_id, file_id, request, x_tenant_id, current_user, session
    )


@admin_router.delete(
    "/{index_id}/{file_id}/local", status_code=status.HTTP_204_NO_CONTENT
)
async def mark_local_file_deleted(
    index_id: str,
    file_id: str,
    feedback_id: str | None = Query(None, alias="feedbackId"),
    room_id: str | None = Query(None, alias="roomId"),
    x_tenant_id: str = Depends(get_verified_tenant_id),
    current_user: User = Depends(require_admin_or_group_admin),
    session: AsyncSession = Depends(get_session),
) -> None:
    """ローカル学習ファイルの削除を記録する（移植元 `markLocalFileDeleted`）。"""
    await FeedbackLearningFileService.mark_local_file_deleted(
        index_id, file_id, feedback_id, room_id, x_tenant_id, current_user, session
    )
