from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import file_deletion, index_visibility
from app.core.file_storage import FileStorage
from app.models.file import File, FileStatus
from app.models.index import IndexType
from app.models.local_feedback_learning_file import LocalFeedbackLearningFile
from app.models.user import User
from app.repositories.file_repository import FileRepository
from app.repositories.index_repository import IndexRepository
from app.repositories.local_feedback_learning_file_repository import (
    LocalFeedbackLearningFileRepository,
)
from app.repositories.message_feedback_repository import MessageFeedbackRepository
from app.repositories.room_repository import RoomRepository
from app.schemas.feedback_learning_file import (
    FeedbackLearningFileResponse,
    LocalFeedbackLearningFileRequest,
)

SUBJECT_REQUIRED_MESSAGE = "feedbackIdまたはroomIdのどちらか一方を指定してください。"
SUBJECT_NOT_FOUND_MESSAGE = "対象が存在しません。"
HIDDEN_FOLDER_MESSAGE = "対象データを操作できない学習先フォルダに含んでいます。"
FOLDER_NOT_FOUND_MESSAGE = "学習先フォルダが存在しません。"
LEARNING_FILE_NOT_FOUND_MESSAGE = "対象の学習ファイルが存在しません。"
LEARNING_FILE_CONFLICT_MESSAGE = "学習ファイルが別のフィードバックに紐づいています。"


@dataclass(frozen=True)
class _Subject:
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


class FeedbackLearningFileService:
    """フィードバック学習ファイルの照会と反映（移植元 `FeedbackLearningFileService` 相当）。"""

    @staticmethod
    async def _require_subject(
        feedback_id: str | None,
        room_id: str | None,
        tenant_id: str,
        session: AsyncSession,
    ) -> _Subject:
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
        _Subject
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
            return _Subject(feedback_id=feedback.id, room_id=None)
        assert room_id is not None
        room = await RoomRepository.find_by_id_and_tenant_id(
            room_id, tenant_id, session
        )
        if room is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=SUBJECT_NOT_FOUND_MESSAGE
            )
        return _Subject(feedback_id=None, room_id=room.id)

    @staticmethod
    async def _assert_visible_folder(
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
        index = await IndexRepository.find_by_id_and_tenant_id(
            index_id, tenant_id, session
        )
        try:
            if index is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=FOLDER_NOT_FOUND_MESSAGE,
                )
            await index_visibility.ensure_visible(
                index, tenant_id, current_user, session
            )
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

    @staticmethod
    async def find_cloud_files(
        feedback_id: str | None,
        room_id: str | None,
        tenant_id: str,
        current_user: User,
        session: AsyncSession,
    ) -> list[FeedbackLearningFileResponse]:
        """対象に紐づく未削除のクラウド学習ファイルを返す。

        対象のクラウド学習ファイルとローカル参照の学習先に、利用者から見えないフォルダが
        1つでもあれば、フォルダの情報を返さずに403にする（移植元と同じ）。

        Parameters
        ----------
        feedback_id : str | None
            フィードバックID。
        room_id : str | None
            ルームID。
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        list[FeedbackLearningFileResponse]
            学習ファイル一覧。

        Raises
        ------
        HTTPException
            対象の指定が不正なら400、見えないフォルダを含むなら403、対象が無ければ404。
        """
        subject = await FeedbackLearningFileService._require_subject(
            feedback_id, room_id, tenant_id, session
        )
        cloud_files = await FileRepository.find_feedback_learning_files(
            tenant_id, subject.feedback_id, subject.room_id, session
        )
        local_index_ids = (
            await LocalFeedbackLearningFileRepository.find_active_index_ids(
                tenant_id, subject.feedback_id, subject.room_id, session
            )
        )
        for index_id in {file.index_id for file in cloud_files}:
            await FeedbackLearningFileService._assert_visible_folder(
                index_id, tenant_id, current_user, IndexType.SAAS_GLOBAL, True, session
            )
        for index_id in set(local_index_ids):
            await FeedbackLearningFileService._assert_visible_folder(
                index_id, tenant_id, current_user, IndexType.LOCAL, True, session
            )
        return [FeedbackLearningFileResponse.from_file(file) for file in cloud_files]

    @staticmethod
    async def delete_cloud_file(
        index_id: str,
        file_id: str,
        feedback_id: str | None,
        room_id: str | None,
        tenant_id: str,
        current_user: User,
        storage: FileStorage,
        session: AsyncSession,
    ) -> None:
        """対象・フォルダ・ファイルIDを照合してクラウド学習ファイルを論理削除する。

        削除済みのファイルへの再試行は、何もせず成功として扱う。

        Parameters
        ----------
        index_id : str
            学習先フォルダID。
        file_id : str
            学習ファイルID。
        feedback_id : str | None
            フィードバックID。
        room_id : str | None
            ルームID。
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        storage : FileStorage
            ファイルストレージ。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        HTTPException
            対象の指定が不正なら400。対象・フォルダ・ファイルが無いか一致しなければ404。
        """
        subject = await FeedbackLearningFileService._require_subject(
            feedback_id, room_id, tenant_id, session
        )
        await FeedbackLearningFileService._assert_visible_folder(
            index_id, tenant_id, current_user, IndexType.SAAS_GLOBAL, False, session
        )
        file: File | None = await FileRepository.find_by_id_and_tenant_id(
            file_id, tenant_id, session
        )
        if (
            file is None
            or file.index_id != index_id
            or not FeedbackLearningFileService._file_matches(subject, file)
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=LEARNING_FILE_NOT_FOUND_MESSAGE,
            )
        if file.status != FileStatus.DELETED:
            await file_deletion.delete_file_record(
                file, tenant_id, False, storage, session
            )

    @staticmethod
    def _file_matches(subject: _Subject, file: File) -> bool:
        """クラウド学習ファイルが対象に紐づくかを返す。

        Parameters
        ----------
        subject : _Subject
            対象。
        file : File
            学習ファイル。

        Returns
        -------
        bool
            対象のフィードバック（またはルーム）に紐づけば True。
        """
        if subject.feedback_id is not None:
            return file.feedback_id == subject.feedback_id
        return file.room_id == subject.room_id

    @staticmethod
    async def record_local_file(
        index_id: str,
        file_id: str,
        request: LocalFeedbackLearningFileRequest,
        tenant_id: str,
        current_user: User,
        session: AsyncSession,
    ) -> None:
        """ローカルで追加学習を確認したファイルの参照を記録する。

        移植元の `ON CONFLICT ... DO UPDATE ... WHERE` と同じ判定を、行を読んでから行う。
        削除済みの記録がある場合は復活させずに成功とし、同じ対象の再記録も成功とする。

        Parameters
        ----------
        index_id : str
            ローカルの学習先フォルダID。
        file_id : str
            ローカル用サーバーのファイルID。
        request : LocalFeedbackLearningFileRequest
            対象と追加学習日時。
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        HTTPException
            対象の指定が不正なら400、対象・フォルダが無ければ404、
            別の対象に紐づいていれば409。
        """
        subject = await FeedbackLearningFileService._require_subject(
            request.feedback_id, request.room_id, tenant_id, session
        )
        await FeedbackLearningFileService._assert_visible_folder(
            index_id, tenant_id, current_user, IndexType.LOCAL, False, session
        )
        try:
            await FeedbackLearningFileService._upsert_local_file(
                index_id, file_id, subject, request, tenant_id, session
            )
        except IntegrityError:
            # 同じ参照の記録が同時に届いて先に挿入された。読み直して同じ判定をやり直す
            await session.rollback()
            await FeedbackLearningFileService._upsert_local_file(
                index_id, file_id, subject, request, tenant_id, session
            )

    @staticmethod
    async def _upsert_local_file(
        index_id: str,
        file_id: str,
        subject: _Subject,
        request: LocalFeedbackLearningFileRequest,
        tenant_id: str,
        session: AsyncSession,
    ) -> None:
        """参照が無ければ挿入し、あれば記録できるかを判定する。

        Parameters
        ----------
        index_id : str
            ローカルの学習先フォルダID。
        file_id : str
            ローカル用サーバーのファイルID。
        subject : _Subject
            確かめた対象。
        request : LocalFeedbackLearningFileRequest
            追加学習日時を含むリクエスト。
        tenant_id : str
            テナントID。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        HTTPException
            未削除の参照が別の対象に紐づいていれば409。
        """
        existing = await LocalFeedbackLearningFileRepository.find(
            tenant_id, index_id, file_id, session
        )
        if existing is None:
            await LocalFeedbackLearningFileRepository.save(
                LocalFeedbackLearningFile(
                    tenant_id=tenant_id,
                    index_id=index_id,
                    id=file_id,
                    feedback_id=subject.feedback_id,
                    room_id=subject.room_id,
                    created_at=request.created_at,
                    deleted=False,
                ),
                session,
            )
            return
        if existing.deleted or subject.matches(existing.feedback_id, existing.room_id):
            return
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=LEARNING_FILE_CONFLICT_MESSAGE
        )

    @staticmethod
    async def mark_local_file_deleted(
        index_id: str,
        file_id: str,
        feedback_id: str | None,
        room_id: str | None,
        tenant_id: str,
        current_user: User,
        session: AsyncSession,
    ) -> None:
        """ローカル学習ファイルの削除を記録する。

        参照がまだ無い場合は、削除済みの行だけを作り、後から届いた追加の記録で
        一覧に復活しないようにする（移植元と同じ）。

        Parameters
        ----------
        index_id : str
            ローカルの学習先フォルダID。
        file_id : str
            ローカル用サーバーのファイルID。
        feedback_id : str | None
            照合するフィードバックID。対象を照合しない場合は None。
        room_id : str | None
            照合するルームID。対象を照合しない場合は None。
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        HTTPException
            フォルダが無ければ404。対象を指定した場合、その指定が不正なら400、
            対象が無いか記録と一致しなければ404。
        """
        await FeedbackLearningFileService._assert_visible_folder(
            index_id, tenant_id, current_user, IndexType.LOCAL, False, session
        )
        subject = _Subject(feedback_id=None, room_id=None)
        if feedback_id is not None or room_id is not None:
            subject = await FeedbackLearningFileService._require_subject(
                feedback_id, room_id, tenant_id, session
            )
        try:
            await FeedbackLearningFileService._mark_deleted(
                index_id, file_id, subject, tenant_id, session
            )
        except IntegrityError:
            # 同じ参照の記録が同時に届いて先に挿入された。読み直して同じ判定をやり直す
            await session.rollback()
            await FeedbackLearningFileService._mark_deleted(
                index_id, file_id, subject, tenant_id, session
            )

    @staticmethod
    async def _mark_deleted(
        index_id: str,
        file_id: str,
        subject: _Subject,
        tenant_id: str,
        session: AsyncSession,
    ) -> None:
        """参照を削除済みにする。無ければ削除済みの行を作る。

        Parameters
        ----------
        index_id : str
            ローカルの学習先フォルダID。
        file_id : str
            ローカル用サーバーのファイルID。
        subject : _Subject
            照合する対象。どちらも None なら照合しない。
        tenant_id : str
            テナントID。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        HTTPException
            対象を指定し、記録と一致しなければ404。
        """
        existing = await LocalFeedbackLearningFileRepository.find(
            tenant_id, index_id, file_id, session
        )
        if existing is None:
            await LocalFeedbackLearningFileRepository.save(
                LocalFeedbackLearningFile(
                    tenant_id=tenant_id,
                    index_id=index_id,
                    id=file_id,
                    feedback_id=subject.feedback_id,
                    room_id=subject.room_id,
                    deleted=True,
                ),
                session,
            )
            return
        no_subject = subject.feedback_id is None and subject.room_id is None
        existing_is_bare_tombstone = (
            existing.deleted
            and existing.feedback_id is None
            and existing.room_id is None
        )
        if (
            no_subject
            or existing_is_bare_tombstone
            or subject.matches(existing.feedback_id, existing.room_id)
        ):
            existing.deleted = True
            await LocalFeedbackLearningFileRepository.save(existing, session)
            return
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=LEARNING_FILE_NOT_FOUND_MESSAGE,
        )
