"""フィードバック学習の対象と学習先フォルダの確認（移植元 `FeedbackLearningFileService` の共通部分）。

学習ファイル API（`FeedbackLearningFileService`）と追加学習の操作 API（`IndexService`）の
両方が同じ確認を要るため、サービス間の呼び出しを避けて core に置く（Issue #599）。
"""

from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import index_visibility
from app.models.index import IndexType
from app.models.user import User
from app.repositories.index_repository import IndexRepository
from app.repositories.message_feedback_repository import MessageFeedbackRepository
from app.repositories.room_repository import RoomRepository

SUBJECT_REQUIRED_MESSAGE = "feedbackIdまたはroomIdのどちらか一方を指定してください。"
SUBJECT_NOT_FOUND_MESSAGE = "対象が存在しません。"
HIDDEN_FOLDER_MESSAGE = "対象データを操作できない学習先フォルダに含んでいます。"
FOLDER_NOT_FOUND_MESSAGE = "学習先フォルダが存在しません。"


@dataclass(frozen=True)
class Subject:
    """学習の対象（フィードバックかルームの一方）。"""

    feedback_id: str | None
    room_id: str | None

    def matches(self, feedback_id: str | None, room_id: str | None) -> bool:
        """指定の対象と一致するかを返す。

        Parameters
        ----------
        feedback_id : str | None
            比べるフィードバックID。
        room_id : str | None
            比べるルームID。

        Returns
        -------
        bool
            フィードバックIDとルームIDがどちらも一致すれば True。
        """
        return self.feedback_id == feedback_id and self.room_id == room_id


async def require_subject(
    feedback_id: str | None,
    room_id: str | None,
    tenant_id: str,
    session: AsyncSession,
) -> Subject:
    """対象をちょうど一方だけ受け取り、テナント内に存在することを確かめる。

    Parameters
    ----------
    feedback_id : str | None
        フィードバックID。
    room_id : str | None
        ルームID。
    tenant_id : str
        テナントID。
    session : AsyncSession
        非同期DBセッション。

    Returns
    -------
    Subject
        確かめた対象。

    Raises
    ------
    HTTPException
        指定が無い・両方ある場合400、テナント内に無い場合404。
    """
    has_feedback = bool(feedback_id and feedback_id.strip())
    has_room = bool(room_id and room_id.strip())
    if has_feedback == has_room:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=SUBJECT_REQUIRED_MESSAGE
        )
    if has_feedback:
        assert feedback_id is not None
        feedback = await MessageFeedbackRepository.find_by_id_and_tenant_id(
            feedback_id, tenant_id, session
        )
        if feedback is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=SUBJECT_NOT_FOUND_MESSAGE,
            )
        return Subject(feedback_id=feedback.id, room_id=None)
    assert room_id is not None
    room = await RoomRepository.find_by_id_and_tenant_id(room_id, tenant_id, session)
    if room is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=SUBJECT_NOT_FOUND_MESSAGE
        )
    return Subject(feedback_id=None, room_id=room.id)


async def assert_visible_folder(
    index_id: str,
    tenant_id: str,
    current_user: User,
    expected_type: IndexType,
    forbid_if_hidden: bool,
    session: AsyncSession,
) -> None:
    """学習先フォルダが利用者から見え、種類が期待どおりかを確かめる。

    Parameters
    ----------
    index_id : str
        学習先フォルダID。
    tenant_id : str
        テナントID。
    current_user : User
        認証済みユーザー。
    expected_type : IndexType
        期待するフォルダの種類。
    forbid_if_hidden : bool
        True なら、無い・見えないフォルダを403にする（一覧で、見えないフォルダの存在を
        404 と区別して伝えるため。移植元と同じ）。False なら404にする。
    session : AsyncSession
        非同期DBセッション。

    Raises
    ------
    HTTPException
        見えない場合403または404、種類が違う場合404。
    """
    index = await IndexRepository.find_by_id_and_tenant_id(index_id, tenant_id, session)
    try:
        if index is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=FOLDER_NOT_FOUND_MESSAGE,
            )
        await index_visibility.ensure_visible(index, tenant_id, current_user, session)
    except HTTPException as error:
        if forbid_if_hidden and error.status_code == status.HTTP_404_NOT_FOUND:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=HIDDEN_FOLDER_MESSAGE
            ) from error
        raise
    if index.type != expected_type:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=FOLDER_NOT_FOUND_MESSAGE
        )
