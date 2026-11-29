import re
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import (
    credit_quota,
    feedback_learning_target,
    file_creation,
    index_visibility,
)
from app.core.file_storage import FileStorage
from app.core.sort import SortOrder
from app.models.file import File, FileStatus
from app.models.index import Index, IndexType
from app.models.message import MessageFeedback
from app.models.user import User, is_tenant_admin
from app.repositories.feedback_learning_operation_guard_repository import (
    CLEANUP_PENDING,
    CLOSED,
    LEGACY_UNKNOWN,
    RETRYABLE,
    RUNNING,
    SUCCEEDED,
    UNKNOWN,
    Cleanup,
    FeedbackLearningOperationGuardRepository,
    LearningOperation,
)
from app.repositories.file_repository import FileRepository
from app.repositories.group_repository import GroupRepository
from app.repositories.group_user_repository import GroupUserRepository
from app.repositories.index_repository import IndexRepository
from app.repositories.message_feedback_repository import MessageFeedbackRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.tenant_endpoint_repository import TenantEndpointRepository
from app.schemas.index import (
    IndexRequest,
    IndexResponse,
    PagedIndexResponse,
    TenantEndpointItemResponse,
)
from app.services.file_service import FileService

SAAS_INDEX_LIMIT = 15
# 移植元 `FeedbackLearningOperationService`
CLEANUP_PENDING_ERROR = "LEARNING_OPERATION_CLEANUP_PENDING"
UNOBSERVED = "UNOBSERVED"
UNRESOLVED_MESSAGE = "追加学習の実行結果を確認できません。成功照合を行ってください。"
OPERATION_ID_INVALID_MESSAGE = "追加学習の操作 ID の形式が不正です。"
OPERATION_SUBJECT_REQUIRED_MESSAGE = (
    "フィードバック ID またはルーム ID のいずれか一方を指定してください。"
)
OPERATION_NOT_FOUND_MESSAGE = "追加学習操作が存在しません。"
_OPERATION_ID_PATTERN = re.compile(r"[0-9a-f]{32}")
# 実行権を取り損ねたとき（同時要求・状態の変化）に状態を読み直す回数（移植元と同じ 2 回）
_MAX_ADD_ATTEMPTS = 2


class IndexService:
    """インデックスに関するビジネスロジック。"""

    @staticmethod
    async def _to_response(
        index: Index,
        tenant_endpoints_by_index_id: dict[str, list],
        group_ids_by_index_id: dict[str, list[str]],
    ) -> IndexResponse:
        """インデックスのモデルからレスポンスを組み立てる。

        Parameters
        ----------
        index : Index
            インデックス。
        tenant_endpoints_by_index_id : dict[str, list]
            インデックスIDごとのテナントエンドポイント一覧。
        group_ids_by_index_id : dict[str, list[str]]
            インデックスIDごとのグループID一覧。

        Returns
        -------
        IndexResponse
            インデックスのレスポンス。
        """
        endpoints = tenant_endpoints_by_index_id.get(index.id, [])
        return IndexResponse(
            id=index.id,
            tenantId=index.tenant_id,
            type=index.type,
            name=index.name,
            description=index.description,
            tenantEndpoints=[
                TenantEndpointItemResponse(
                    id=endpoint.id,
                    tenantId=endpoint.tenant_id,
                    type=endpoint.type.value,
                    endpointName=endpoint.endpoint_name,
                    endpoint=endpoint.endpoint,
                )
                for endpoint in endpoints
            ],
            groupIds=group_ids_by_index_id.get(index.id, []),
            add=index.add,
            delete=index.delete,
            get=index.get,
            createdAt=index.created_at,
            updatedAt=index.updated_at,
        )

    @staticmethod
    async def _to_paged_response(
        indexes: list[Index],
        total: int,
        tenant_id: str,
        page: int,
        size: int,
        session: AsyncSession,
    ) -> PagedIndexResponse:
        """インデックス一覧からページングレスポンスを組み立てる。

        Parameters
        ----------
        indexes : list[Index]
            インデックス一覧。
        total : int
            条件に合う総件数。
        tenant_id : str
            テナントID。
        page : int
            ページ番号（0始まり）。
        size : int
            1ページあたりの件数。
        session : AsyncSession
            データベースセッション。

        Returns
        -------
        PagedIndexResponse
            インデックス一覧のページングレスポンス。
        """
        index_ids = [i.id for i in indexes]
        tenant_endpoints_by_index_id = (
            await IndexRepository.find_tenant_endpoints_grouped_by_index_ids(
                index_ids, tenant_id, session
            )
        )
        group_ids_by_index_id = (
            await IndexRepository.find_group_ids_grouped_by_index_ids(
                index_ids, tenant_id, session
            )
        )
        content = [
            await IndexService._to_response(
                index, tenant_endpoints_by_index_id, group_ids_by_index_id
            )
            for index in indexes
        ]
        return PagedIndexResponse(
            content=content, totalElements=total, number=page, size=size
        )

    @staticmethod
    async def list_indexes(
        tenant_id: str,
        current_user: User,
        group_id: str | None,
        search: str | None,
        sort: Sequence[SortOrder],
        page: int,
        size: int,
        session: AsyncSession,
    ) -> PagedIndexResponse:
        """インデックス一覧をページネーションで取得する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        group_id : str | None
            グループでの絞り込み。
        search : str | None
            名前・説明の部分一致検索文字列。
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
        PagedIndexResponse
            ページネーション済みインデックス一覧。
        """
        if group_id:
            if not is_tenant_admin(current_user):
                admin_group_ids = (
                    await GroupUserRepository.find_admin_group_ids_for_user(
                        tenant_id, current_user.id, session
                    )
                )
                if group_id not in admin_group_ids:
                    return PagedIndexResponse(
                        content=[], totalElements=0, number=page, size=size
                    )
            indexes, total = await IndexRepository.find_page(
                tenant_id,
                search,
                group_id,
                None,
                None,
                sort,
                page,
                size,
                session,
            )
        else:
            (
                allowed_index_ids,
                allowed_group_ids,
            ) = await index_visibility.resolve_visibility_scope(
                tenant_id, current_user, session
            )
            indexes, total = await IndexRepository.find_page(
                tenant_id,
                search,
                None,
                allowed_index_ids,
                allowed_group_ids,
                sort,
                page,
                size,
                session,
            )

        return await IndexService._to_paged_response(
            indexes, total, tenant_id, page, size, session
        )

    @staticmethod
    async def get_index(
        index_id: str, tenant_id: str, current_user: User, session: AsyncSession
    ) -> IndexResponse:
        """インデックス詳細を取得する。

        移植元同様、一覧と同じ可視性ロジックで再チェックし、見えない場合は404を返す。

        Parameters
        ----------
        index_id : str
            インデックスID。
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        IndexResponse
            インデックス詳細。

        Raises
        ------
        HTTPException
            インデックスが存在しない、または可視範囲外の場合404を返す。
        """
        index = await IndexRepository.find_by_id_and_tenant_id(
            index_id, tenant_id, session
        )
        if not index:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="インデックスが存在しません。",
            )

        await index_visibility.ensure_visible(index, tenant_id, current_user, session)

        tenant_endpoints_by_index_id = (
            await IndexRepository.find_tenant_endpoints_grouped_by_index_ids(
                [index.id], tenant_id, session
            )
        )
        group_ids_by_index_id = (
            await IndexRepository.find_group_ids_grouped_by_index_ids(
                [index.id], tenant_id, session
            )
        )
        return await IndexService._to_response(
            index, tenant_endpoints_by_index_id, group_ids_by_index_id
        )

    @staticmethod
    async def _resolve_endpoint_ids(
        tenant_id: str, endpoint_ids: list[str], session: AsyncSession
    ) -> list[str]:
        """指定されたテナントエンドポイントIDが、テナント内に存在することを確かめる。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        endpoint_ids : list[str]
            テナントエンドポイントIDの一覧。
        session : AsyncSession
            データベースセッション。

        Returns
        -------
        list[str]
            検証済みのテナントエンドポイントID。
        """
        endpoints = await TenantEndpointRepository.find_by_ids_and_tenant_id(
            endpoint_ids, tenant_id, session
        )
        if len(endpoints) != len(set(endpoint_ids)):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="指定されたテナントエンドポイントが見つかりません。",
            )
        return [e.id for e in endpoints]

    @staticmethod
    async def _resolve_group_ids(
        tenant_id: str, group_ids: list[str] | None, session: AsyncSession
    ) -> list[str]:
        """指定されたグループIDが、テナント内に存在することを確かめる。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        group_ids : list[str] | None
            グループIDの一覧。
        session : AsyncSession
            データベースセッション。

        Returns
        -------
        list[str]
            検証済みのグループID。指定がなければ空リスト。
        """
        if not group_ids:
            return []
        groups = await GroupRepository.find_by_tenant_id_and_ids(
            tenant_id, group_ids, session
        )
        if len(groups) != len(set(group_ids)):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="指定されたグループの一部が見つかりません。",
            )
        return [g.id for g in groups]

    @staticmethod
    async def create_index(
        tenant_id: str, req: IndexRequest, session: AsyncSession
    ) -> IndexResponse:
        """インデックスを新規作成する。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        req : IndexRequest
            作成リクエスト。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        IndexResponse
            作成したインデックス。

        Raises
        ------
        HTTPException
            SAAS_GLOBALインデックスが既に15件ある場合400を返す。
            指定されたエンドポイント・グループが存在しない場合404を返す。
        """
        if req.type == IndexType.SAAS_GLOBAL:
            existing_count = await IndexRepository.count_saas_indexes(
                tenant_id, session
            )
            if existing_count >= SAAS_INDEX_LIMIT:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="SaaS側のインデックスは15個までしか作成できません。",
                )

        endpoint_ids = await IndexService._resolve_endpoint_ids(
            tenant_id, req.endpointIds, session
        )
        group_ids = await IndexService._resolve_group_ids(
            tenant_id, req.groupIds, session
        )

        index = Index(
            tenant_id=tenant_id,
            name=req.name,
            description=req.description,
            type=req.type,
            add=req.add,
            delete=req.delete,
            get=req.get,
        )
        session.add(index)
        await session.flush()

        await IndexRepository.replace_endpoints_for_index(
            index.id, tenant_id, endpoint_ids, session
        )
        await IndexRepository.replace_groups_for_index(
            index.id, tenant_id, group_ids, session
        )
        await session.commit()
        await session.refresh(index)

        tenant_endpoints_by_index_id = (
            await IndexRepository.find_tenant_endpoints_grouped_by_index_ids(
                [index.id], tenant_id, session
            )
        )
        group_ids_by_index_id = (
            await IndexRepository.find_group_ids_grouped_by_index_ids(
                [index.id], tenant_id, session
            )
        )
        return await IndexService._to_response(
            index, tenant_endpoints_by_index_id, group_ids_by_index_id
        )

    @staticmethod
    async def update_index(
        index_id: str,
        tenant_id: str,
        req: IndexRequest,
        current_user: User,
        session: AsyncSession,
    ) -> IndexResponse:
        """インデックスを更新する（移植元同様、部分更新ではなく全フィールド置換）。

        グループ管理者が自分の管理範囲外のインデックスを更新できないよう、
        一覧・詳細取得と同じ可視性ロジックで検証する（移植元Javaにはこのチェックは
        存在しないが、本APIの他エンドポイント・他ドメインAPIとは異なりインデックスは
        `groupId`によるアクセス制御が特に重要なため、FastAPI版では一貫性を優先して追加する）。

        Parameters
        ----------
        index_id : str
            更新対象のインデックスID。
        tenant_id : str
            テナントID。
        req : IndexRequest
            更新リクエスト。
        current_user : User
            認証済みユーザー。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        IndexResponse
            更新後のインデックス。

        Raises
        ------
        HTTPException
            インデックスが存在しない、または可視範囲外の場合404を返す。
            指定されたエンドポイント・グループが存在しない場合404を返す
            （SAAS_GLOBALの15件上限チェックは移植元同様、更新時はスキップする）。
        """
        index = await IndexRepository.find_by_id_and_tenant_id(
            index_id, tenant_id, session
        )
        if not index:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="インデックスが存在しません。",
            )

        await index_visibility.ensure_visible(index, tenant_id, current_user, session)

        endpoint_ids = await IndexService._resolve_endpoint_ids(
            tenant_id, req.endpointIds, session
        )
        group_ids = await IndexService._resolve_group_ids(
            tenant_id, req.groupIds, session
        )

        index.name = req.name
        index.description = req.description
        index.type = req.type
        index.add = req.add
        index.delete = req.delete
        index.get = req.get
        session.add(index)

        await IndexRepository.replace_endpoints_for_index(
            index.id, tenant_id, endpoint_ids, session
        )
        await IndexRepository.replace_groups_for_index(
            index.id, tenant_id, group_ids, session
        )
        await session.commit()
        await session.refresh(index)

        tenant_endpoints_by_index_id = (
            await IndexRepository.find_tenant_endpoints_grouped_by_index_ids(
                [index.id], tenant_id, session
            )
        )
        group_ids_by_index_id = (
            await IndexRepository.find_group_ids_grouped_by_index_ids(
                [index.id], tenant_id, session
            )
        )
        return await IndexService._to_response(
            index, tenant_endpoints_by_index_id, group_ids_by_index_id
        )

    @staticmethod
    async def delete_index(
        index_id: str,
        tenant_id: str,
        current_user: User,
        storage: FileStorage,
        session: AsyncSession,
    ) -> None:
        """インデックスを削除する。存在しない場合は何もしない（冪等）。

        `indexes_endpoints`・`indexes_groups`はDBのON DELETE CASCADEにより連動削除される。
        グループ管理者が自分の管理範囲外のインデックスを削除できないよう、
        `update_index`と同様に可視性チェックを行う。

        ファイルの行は外部キーでインデックスと一緒に消えるが、ストレージ上の実体は
        消えないため、先にファイルを1件ずつ物理削除する（移植元`IndexService.deleteIndex`）。
        `FileService.delete_file`は1件ごとにコミットするため、途中で失敗しても、
        消せたファイルの行と実体は食い違わない。失敗したらインデックスは消さず、
        中身が残ったままインデックスだけが消えて画面から触れなくなることを防ぐ。
        `LOCAL`型はファイルがローカル用サーバー側にあるため、ストレージには触れない。
        論理削除済み（`DELETED`）のファイルは、削除時に実体を消し済みなのでスキップする。

        Parameters
        ----------
        index_id : str
            削除対象のインデックスID。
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
            グループ管理者が可視範囲外のインデックスを指定した場合404を返す
            （存在しないインデックスの指定自体は冪等に扱い、何もしない）。
        """
        index = await IndexRepository.find_by_id_and_tenant_id(
            index_id, tenant_id, session
        )
        if not index:
            return

        await index_visibility.ensure_visible(index, tenant_id, current_user, session)

        if index.type != IndexType.LOCAL:
            files = await FileRepository.find_by_index_id_and_tenant_id(
                index_id, tenant_id, session
            )
            for file in files:
                if file.status == FileStatus.DELETED:
                    continue
                await FileService.delete_file(
                    index_id, file.id, tenant_id, True, storage, session
                )

        await IndexRepository.delete(index, session)

    @staticmethod
    def sync_index() -> None:
        """インデックスを同期する。

        移植元`FileService.syncFiles`相当。SAAS環境ではファイル一括同期機能自体が
        未実装であり、移植元は常にエラーを返すスタブ実装のため、その挙動をそのまま踏襲する。

        Raises
        ------
        HTTPException
            常に400を返す。
        """
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="ファイル一括同期機能はローカルAPIサーバしか対応していません。",
        )

    @staticmethod
    async def additional_learning(
        index_id: str,
        tenant_id: str,
        current_user: User,
        feedback_id: str | None,
        room_id: str | None,
        upload: UploadFile,
        storage: FileStorage,
        session: AsyncSession,
    ) -> File:
        """インデックスへ追加学習用のファイルを登録する。

        移植元`FileService.additionalLearning`相当。`feedbackId`指定時は特定の質問回答
        ペアを、`roomId`指定時はルーム内の全メッセージを学習データソースとして扱う。

        ファイルのストレージ保存・DB作成処理は、`FileService.create_file`と共通する
        ロジックのため`core.file_creation`に切り出したものを再利用する（`xxx_service.py`
        が別の`yyy_service.py`を呼ぶ構造を避けるため）。

        Parameters
        ----------
        index_id : str
            インデックスID。
        tenant_id : str
            テナントID。
        current_user : User
            追加学習を実行するユーザー。
        feedback_id : str | None
            学習データソースとするフィードバックID。`room_id`と排他。
        room_id : str | None
            学習データソースとするルームID。`feedback_id`と排他。
        upload : UploadFile
            追加学習用のアップロードファイル。
        storage : FileStorage
            ファイルストレージ。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        File
            追加学習で作成したファイル。

        Raises
        ------
        HTTPException
            `feedback_id`・`room_id`のどちらも未指定、または両方指定の場合400。
            インデックスが存在しない場合404、`LOCAL`インデックスの場合400、
            当月クレジット上限超過の場合429を返す。指定された`feedback_id`・`room_id`が
            テナント内に存在しない場合404を返す（`files.feedback_id`は単一列FKのため、
            テナントスコープでの事前存在確認を行わないと他テナントのフィードバックへ
            黙って紐付いてしまう）。
        """
        IndexService._validate_learning_source(feedback_id, room_id)

        index = await IndexRepository.find_by_id_and_tenant_id(
            index_id, tenant_id, session
        )
        if index is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="インデックスが存在しません。",
            )
        file_creation.ensure_not_local(index)
        await credit_quota.enforce_within_quota(tenant_id, session)

        feedback, name, reference = await IndexService._find_learning_source(
            feedback_id, room_id, tenant_id, session
        )

        learned_file = await file_creation.create_file_record(
            index,
            name,
            "フィードバック学習",
            reference,
            current_user,
            upload,
            tenant_id,
            storage,
            session,
            feedback_id,
            room_id,
        )

        if feedback is not None:
            feedback.index_id = index_id
            await MessageFeedbackRepository.save(feedback, session)
        return learned_file

    @staticmethod
    def _validate_learning_source(feedback_id: str | None, room_id: str | None) -> None:
        """追加学習のデータソースがちょうど一方だけ指定されていることを確かめる。

        Parameters
        ----------
        feedback_id : str | None
            フィードバックID。
        room_id : str | None
            ルームID。

        Raises
        ------
        HTTPException
            どちらも未指定、または両方指定の場合400。
        """
        if (feedback_id is None) == (room_id is None):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="追加学習のデータソースが正しく指定されていません。",
            )

    @staticmethod
    async def _find_learning_source(
        feedback_id: str | None,
        room_id: str | None,
        tenant_id: str,
        session: AsyncSession,
    ) -> tuple[MessageFeedback | None, str, str]:
        """データソースをテナント内で確かめ、学習ファイルの名前と参照情報を決める。

        `files.feedback_id`は単一列FK（テナント条件を含まない）のため、テナントIDで存在を
        確かめないと、他テナントのフィードバックへ黙って紐付いてしまう。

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
        tuple[MessageFeedback | None, str, str]
            フィードバック（ルームなら None）、ファイル名、参照情報。

        Raises
        ------
        HTTPException
            フィードバック・ルームがテナント内に無い場合404。
        """
        if feedback_id is not None:
            feedback = await MessageFeedbackRepository.find_by_id_and_tenant_id(
                feedback_id, tenant_id, session
            )
            if feedback is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="指定されたフィードバックが見つかりません。",
                )
            return (
                feedback,
                f"追加学習_{feedback_id}.md",
                f"フィードバック_{feedback_id}",
            )
        assert room_id is not None
        room = await RoomRepository.find_by_id_and_tenant_id(
            room_id, tenant_id, session
        )
        if room is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="指定されたルームが見つかりません。",
            )
        # 移植元同様、roomId指定時もreferenceの接頭辞は「フィードバック_」のまま
        return None, f"追加学習_ルーム_{room_id}.md", f"フィードバック_{room_id}"

    @staticmethod
    def _validate_operation_request(
        operation_id: str, feedback_id: str | None, room_id: str | None
    ) -> None:
        """操作IDの形式と、対象の指定を確かめる（移植元 `validateRequest`）。

        Parameters
        ----------
        operation_id : str
            操作ID。
        feedback_id : str | None
            フィードバックID。
        room_id : str | None
            ルームID。

        Raises
        ------
        HTTPException
            形式が違う、または対象の指定が一方だけでない場合400。
        """
        if not _OPERATION_ID_PATTERN.fullmatch(operation_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=OPERATION_ID_INVALID_MESSAGE,
            )
        blank = (feedback_id is not None and not feedback_id.strip()) or (
            room_id is not None and not room_id.strip()
        )
        if blank or (feedback_id is None) == (room_id is None):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=OPERATION_SUBJECT_REQUIRED_MESSAGE,
            )

    @staticmethod
    async def add_learning_operation(
        operation_id: str,
        index_id: str,
        tenant_id: str,
        current_user: User,
        feedback_id: str | None,
        room_id: str | None,
        upload: UploadFile,
        storage: FileStorage,
        session: AsyncSession,
    ) -> File:
        """操作IDを指定して追加学習する（移植元 `FeedbackLearningOperationService.add`）。

        同じ操作IDで成功済みなら、そのファイルを返す。再試行できる操作だけを実行し直す。

        Parameters
        ----------
        operation_id : str
            画面が発行した32桁の16進数の操作ID。
        index_id : str
            学習先フォルダID。
        tenant_id : str
            テナントID。
        current_user : User
            追加学習を実行するユーザー。
        feedback_id : str | None
            フィードバックID。`room_id`と排他。
        room_id : str | None
            ルームID。`feedback_id`と排他。
        upload : UploadFile
            追加学習用のアップロードファイル。
        storage : FileStorage
            ファイルストレージ。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        File
            学習したファイル、または同じ操作IDで成功済みのファイル。

        Raises
        ------
        HTTPException
            入力が不正なら400、対象がテナント内に無ければ404、結果が分からない・対象が
            一致しない・終了済みなら409、失敗して再試行できるなら422、後片付けが済まなければ503。
        """
        IndexService._validate_operation_request(operation_id, feedback_id, room_id)
        # 移植元は対象の存在を確かめずに実行する。こちらは既存の追加学習と同じく、
        # 実行権を取る前にテナント内の存在を確かめる（操作ガードを作らずに 404 を返す）
        feedback, name, reference = await IndexService._find_learning_source(
            feedback_id, room_id, tenant_id, session
        )
        # 失敗時の rollback で ORM のオブジェクトは期限切れになり、非同期では読み直せない。
        # 実行に使う値は、ここで取り出しておく
        source = _LearningSource(
            feedback_id=None if feedback is None else feedback.id,
            name=name,
            reference=reference,
            user_id=current_user.id,
        )
        repo = FeedbackLearningOperationGuardRepository

        # 実行権を取り損ねたら（同時要求が先に取った・状態が変わった）、状態を読み直す
        for _ in range(_MAX_ADD_ATTEMPTS):
            operation = await repo.find(tenant_id, operation_id, session)

            if operation is None:
                existing = await FileRepository.find_by_id_and_tenant_id(
                    operation_id, tenant_id, session
                )
                if existing is not None:
                    if _matches_target(
                        existing, operation_id, index_id, feedback_id, room_id
                    ):
                        return existing
                    raise _conflict(
                        "追加学習の操作 ID に紐づくファイルを確認できません。"
                    )
                if await repo.claim_for_execution(
                    tenant_id, operation_id, index_id, feedback_id, room_id, session
                ):
                    return await IndexService._execute_learning_operation(
                        operation_id, index_id, tenant_id, current_user, feedback_id,
                        room_id, source, upload, storage, session,
                    )  # fmt: skip
                continue

            if operation.state == LEGACY_UNKNOWN:
                existing = await FileRepository.find_by_id_and_tenant_id(
                    operation_id, tenant_id, session
                )
                if existing is not None and _matches_target(
                    existing, operation_id, index_id, feedback_id, room_id
                ):
                    return existing
                raise _conflict(
                    "既存の追加学習操作の結果を確認できません。成功照合のみ行えます。"
                )

            if not operation.is_bound_to(index_id, feedback_id, room_id):
                raise _conflict("追加学習の操作 ID と学習対象が一致しません。")
            if operation.state == CLOSED:
                raise _conflict("この追加学習操作は終了済みです。")
            if operation.state == CLEANUP_PENDING:
                await IndexService._complete_pending_cleanup(
                    operation, storage, session
                )
                continue
            if operation.state in (RUNNING, UNKNOWN):
                raise _conflict(UNRESOLVED_MESSAGE)
            if operation.state == SUCCEEDED:
                return await IndexService._find_successful_file(operation, session)
            if operation.state == RETRYABLE and await repo.claim_for_execution(
                tenant_id, operation_id, index_id, feedback_id, room_id, session
            ):
                return await IndexService._execute_learning_operation(
                    operation_id, index_id, tenant_id, current_user, feedback_id,
                    room_id, source, upload, storage, session,
                )  # fmt: skip
        raise _conflict(UNRESOLVED_MESSAGE)

    @staticmethod
    async def find_learning_operation_state(
        operation_id: str,
        index_id: str,
        tenant_id: str,
        current_user: User,
        feedback_id: str | None,
        room_id: str | None,
        session: AsyncSession,
    ) -> str:
        """追加学習の操作状態を返す（移植元 `FeedbackLearningOperationService.findState`）。

        Parameters
        ----------
        operation_id : str
            操作ID。
        index_id : str
            学習先フォルダID。
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        feedback_id : str | None
            フィードバックID。
        room_id : str | None
            ルームID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        str
            操作の状態。まだ届いていない操作なら `UNOBSERVED`。

        Raises
        ------
        HTTPException
            入力が不正なら400、対象・学習先・操作を確認できなければ404。
        """
        operation = await IndexService._find_authorized_operation(
            operation_id,
            index_id,
            tenant_id,
            current_user,
            feedback_id,
            room_id,
            session,
        )
        return UNOBSERVED if operation is None else operation.state

    @staticmethod
    async def close_learning_operation(
        operation_id: str,
        index_id: str,
        tenant_id: str,
        current_user: User,
        feedback_id: str | None,
        room_id: str | None,
        storage: FileStorage,
        session: AsyncSession,
    ) -> str:
        """終了した追加学習の後片付けをして、再実行を止める（移植元 `close`）。

        後片付けが要る操作・再試行できる操作だけを閉じる。それ以外は状態を変えずに返す。

        Parameters
        ----------
        operation_id : str
            操作ID。
        index_id : str
            学習先フォルダID。
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        feedback_id : str | None
            フィードバックID。
        room_id : str | None
            ルームID。
        storage : FileStorage
            ファイルストレージ。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        str
            最新の操作状態。

        Raises
        ------
        HTTPException
            入力が不正なら400、対象・学習先・操作を確認できなければ404、
            後片付けが済まなければ503。
        """
        operation = await IndexService._find_authorized_operation(
            operation_id,
            index_id,
            tenant_id,
            current_user,
            feedback_id,
            room_id,
            session,
        )
        if operation is None:
            return UNOBSERVED
        if operation.state not in (CLEANUP_PENDING, RETRYABLE):
            return operation.state
        try:
            state = await FeedbackLearningOperationGuardRepository.close(
                operation, _storage_cleanup(storage), session
            )
        except Exception as failure:
            raise _cleanup_pending() from failure
        if state is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=OPERATION_NOT_FOUND_MESSAGE,
            )
        return state

    @staticmethod
    async def _find_authorized_operation(
        operation_id: str,
        index_id: str,
        tenant_id: str,
        current_user: User,
        feedback_id: str | None,
        room_id: str | None,
        session: AsyncSession,
    ) -> LearningOperation | None:
        """利用者が扱える、学習先・対象が一致する操作を返す。

        Parameters
        ----------
        operation_id : str
            操作ID。
        index_id : str
            学習先フォルダID。
        tenant_id : str
            テナントID。
        current_user : User
            認証済みユーザー。
        feedback_id : str | None
            フィードバックID。
        room_id : str | None
            ルームID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        LearningOperation | None
            操作。まだ届いていなければ None。

        Raises
        ------
        HTTPException
            入力が不正なら400、対象・学習先・操作を確認できなければ404。
        """
        IndexService._validate_operation_request(operation_id, feedback_id, room_id)
        # 移植元 `assertCloudOperationTarget`
        await feedback_learning_target.require_subject(
            feedback_id, room_id, tenant_id, session
        )
        await feedback_learning_target.assert_visible_folder(
            index_id, tenant_id, current_user, IndexType.SAAS_GLOBAL, False, session
        )
        operation = await FeedbackLearningOperationGuardRepository.find(
            tenant_id, operation_id, session
        )
        if operation is None or operation.is_bound_to(index_id, feedback_id, room_id):
            return operation
        if operation.state == LEGACY_UNKNOWN:
            # 旧形式の記録はファイルで対象を照合できる場合だけ開示する（移植元と同じ）
            existing = await FileRepository.find_by_id_and_tenant_id(
                operation_id, tenant_id, session
            )
            if existing is not None and _matches_target(
                existing, operation_id, index_id, feedback_id, room_id
            ):
                return operation
            return None
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=OPERATION_NOT_FOUND_MESSAGE
        )

    @staticmethod
    async def _execute_learning_operation(
        operation_id: str,
        index_id: str,
        tenant_id: str,
        current_user: User,
        feedback_id: str | None,
        room_id: str | None,
        source: "_LearningSource",
        upload: UploadFile,
        storage: FileStorage,
        session: AsyncSession,
    ) -> File:
        """実行権を取った操作で追加学習する（移植元 `execute`）。

        Parameters
        ----------
        operation_id : str
            操作ID。学習ファイルのIDにもする。
        index_id : str
            学習先フォルダID。
        tenant_id : str
            テナントID。
        current_user : User
            追加学習を実行するユーザー。
        feedback_id : str | None
            フィードバックID。
        room_id : str | None
            ルームID。
        source : _LearningSource
            確かめたデータソース。
        upload : UploadFile
            追加学習用のアップロードファイル。
        storage : FileStorage
            ファイルストレージ。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        File
            学習したファイル。

        Raises
        ------
        HTTPException
            失敗して再試行できるなら422、後片付けが済まなければ503、結果が分からなければ409。
        """
        try:
            return await IndexService._create_operation_file(
                operation_id, index_id, tenant_id, current_user, feedback_id, room_id,
                source, upload, storage, session,
            )  # fmt: skip
        except file_creation.AdditionalLearningOperationFailure as failure:
            await session.rollback()
            return await IndexService._handle_known_failure(
                tenant_id, operation_id, failure, storage, session
            )
        except Exception:
            await session.rollback()
            committed = await IndexService._find_committed_success(
                tenant_id, operation_id, session
            )
            if committed is not None:
                return committed
            await IndexService._mark_unknown_if_running(
                tenant_id, operation_id, session
            )
            raise _conflict(UNRESOLVED_MESSAGE) from None

    @staticmethod
    async def _create_operation_file(
        operation_id: str,
        index_id: str,
        tenant_id: str,
        current_user: User,
        feedback_id: str | None,
        room_id: str | None,
        source: "_LearningSource",
        upload: UploadFile,
        storage: FileStorage,
        session: AsyncSession,
    ) -> File:
        """学習ファイルを保存し、成功を記録する（移植元 `createFileWithAzureStorage`）。

        失敗した時点の外部書き込みの状態に応じて、後片付けしてよいかを
        `AdditionalLearningOperationFailure` で伝える。

        Parameters
        ----------
        operation_id : str
            操作ID。学習ファイルのIDにもする。
        index_id : str
            学習先フォルダID。
        tenant_id : str
            テナントID。
        current_user : User
            追加学習を実行するユーザー。
        feedback_id : str | None
            フィードバックID。
        room_id : str | None
            ルームID。
        source : _LearningSource
            確かめたデータソース。
        upload : UploadFile
            追加学習用のアップロードファイル。
        storage : FileStorage
            ファイルストレージ。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        File
            学習したファイル。

        Raises
        ------
        AdditionalLearningOperationFailure
            失敗が判明した場合。
        HTTPException
            操作IDのファイルが既にある場合409（結果不明として扱われる）。
        """
        try:
            index = await IndexRepository.find_by_id_and_tenant_id(
                index_id, tenant_id, session
            )
            if index is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="インデックスが存在しません。",
                )
            file_creation.ensure_not_local(index)
            await credit_quota.enforce_within_quota(tenant_id, session)
        except Exception as failure:
            # まだ何も書いていないため、後片付けは要らない
            raise file_creation.AdditionalLearningOperationFailure(
                "追加学習を開始できませんでした。", cleanup_safe=True, storage_url=None
            ) from failure
        if (
            await FileRepository.find_by_id_and_tenant_id(
                operation_id, tenant_id, session
            )
            is not None
        ):
            raise _conflict("追加学習の操作 ID は使用済みです。")

        content = await upload.read()
        filename = upload.filename or source.name
        # 保存の要求を出したあとの例外は、実体が残ったかが分からないため結果不明にする
        # （移植元の blobWriteRequested・blobWriteConfirmed の判定と同じ）
        storage_url = await storage.upload(tenant_id, operation_id, filename, content)
        try:
            await FeedbackLearningOperationGuardRepository.save_manifest(
                tenant_id, operation_id, storage_url, session
            )
            file = File(
                id=operation_id,
                tenant_id=tenant_id,
                name=source.name,
                display_name="フィードバック学習",
                reference=source.reference,
                status=FileStatus.ENABLE,
                user_id=source.user_id,
                index_id=index_id,
                storage_url=storage_url,
                feedback_id=feedback_id,
                room_id=room_id,
            )
            return await FeedbackLearningOperationGuardRepository.save_succeeded_file(
                file, source.feedback_id, tenant_id, operation_id, session
            )
        except Exception as failure:
            # 保存を確かめた実体は、ファイルの記録がコミットされていないため消してよい
            raise file_creation.AdditionalLearningOperationFailure(
                "追加学習に失敗しました。", cleanup_safe=True, storage_url=storage_url
            ) from failure

    @staticmethod
    async def _handle_known_failure(
        tenant_id: str,
        operation_id: str,
        failure: "file_creation.AdditionalLearningOperationFailure",
        storage: FileStorage,
        session: AsyncSession,
    ) -> File:
        """失敗が判明した操作を後片付けし、再試行できることを伝える（移植元 `handleKnownFailure`）。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        operation_id : str
            操作ID。
        failure : AdditionalLearningOperationFailure
            判明した失敗。
        storage : FileStorage
            ファイルストレージ。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        File
            返さない（常に例外を送出する）。

        Raises
        ------
        HTTPException
            後片付けが済めば422、済まなければ503、状態を保存できなければ409。
        """
        repo = FeedbackLearningOperationGuardRepository
        if not failure.cleanup_safe:
            await repo.mark_unknown(tenant_id, operation_id, session)
            raise _conflict(
                "追加学習の外部処理結果を確認できません。成功照合を行ってください。"
            )
        try:
            await repo.mark_cleanup_pending(
                tenant_id, operation_id, failure.storage_url, session
            )
        except Exception:
            await IndexService._mark_unknown_if_running(
                tenant_id, operation_id, session
            )
            raise _conflict(
                "追加学習の失敗状態を保存できません。外部処理の結果を確認してください。"
            ) from None
        operation = await repo.find(tenant_id, operation_id, session)
        if operation is not None:
            await IndexService._complete_pending_cleanup(operation, storage, session)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="追加学習に失敗しました。後片付けが完了したため、同じ操作 ID で再試行できます。",
        ) from failure

    @staticmethod
    async def _complete_pending_cleanup(
        operation: LearningOperation, storage: FileStorage, session: AsyncSession
    ) -> None:
        """後片付けが要る操作を後片付けし、再試行できる状態にする。

        Parameters
        ----------
        operation : LearningOperation
            操作。
        storage : FileStorage
            ファイルストレージ。
        session : AsyncSession
            非同期DBセッション。

        Raises
        ------
        HTTPException
            後片付けに失敗した場合503（`LEARNING_OPERATION_CLEANUP_PENDING`）。
        """
        try:
            await FeedbackLearningOperationGuardRepository.cleanup_and_finish(
                operation.tenant_id,
                operation.operation_id,
                _storage_cleanup(storage),
                session,
            )
        except Exception as failure:
            raise _cleanup_pending() from failure

    @staticmethod
    async def _find_successful_file(
        operation: LearningOperation, session: AsyncSession
    ) -> File:
        """成功した操作の学習ファイルを返す。

        Parameters
        ----------
        operation : LearningOperation
            成功した操作。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        File
            学習ファイル。

        Raises
        ------
        HTTPException
            ファイルが無い・対象が一致しない場合409。
        """
        file = await FileRepository.find_by_id_and_tenant_id(
            operation.operation_id, operation.tenant_id, session
        )
        if file is None:
            raise _conflict("成功した追加学習ファイルを確認できません。")
        if not _matches_target(
            file,
            operation.operation_id,
            operation.index_id,
            operation.feedback_id,
            operation.room_id,
        ):
            raise _conflict("追加学習の操作 ID に紐づくファイルを確認できません。")
        return file

    @staticmethod
    async def _find_committed_success(
        tenant_id: str, operation_id: str, session: AsyncSession
    ) -> File | None:
        """例外の後でも成功がコミットされていれば、その学習ファイルを返す。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        operation_id : str
            操作ID。
        session : AsyncSession
            非同期DBセッション。

        Returns
        -------
        File | None
            成功していれば学習ファイル。確かめられなければ None。
        """
        try:
            current = await FeedbackLearningOperationGuardRepository.find(
                tenant_id, operation_id, session
            )
            if current is None or current.state != SUCCEEDED:
                return None
            file = await FileRepository.find_by_id_and_tenant_id(
                operation_id, tenant_id, session
            )
            if file is None or not current.is_bound_to(
                file.index_id, file.feedback_id, file.room_id
            ):
                return None
            return file
        except Exception:
            # DB 障害で確かめられないときは、成功とみなさず結果不明として扱う
            await session.rollback()
            return None

    @staticmethod
    async def _mark_unknown_if_running(
        tenant_id: str, operation_id: str, session: AsyncSession
    ) -> None:
        """実行中のままの操作を、結果が分からない状態にする。

        Parameters
        ----------
        tenant_id : str
            テナントID。
        operation_id : str
            操作ID。
        session : AsyncSession
            非同期DBセッション。
        """
        try:
            current = await FeedbackLearningOperationGuardRepository.find(
                tenant_id, operation_id, session
            )
            if current is not None and current.state == RUNNING:
                await FeedbackLearningOperationGuardRepository.mark_unknown(
                    tenant_id, operation_id, session
                )
        except Exception:
            # DB 障害で状態を保存できない場合も、RUNNING は再実行を拒否する（移植元と同じ）
            await session.rollback()


@dataclass(frozen=True)
class _LearningSource:
    """確かめた追加学習のデータソース。"""

    feedback_id: str | None
    name: str
    reference: str
    user_id: UUID


def _matches_target(
    file: File,
    operation_id: str,
    index_id: str | None,
    feedback_id: str | None,
    room_id: str | None,
) -> bool:
    """学習ファイルが操作の学習対象と一致し、有効かを返す。

    Parameters
    ----------
    file : File
        学習ファイル。
    operation_id : str
        操作ID。
    index_id : str | None
        学習先フォルダID。
    feedback_id : str | None
        フィードバックID。
    room_id : str | None
        ルームID。

    Returns
    -------
    bool
        一致して有効なら True。
    """
    return (
        file.status == FileStatus.ENABLE
        and file.id == operation_id
        and file.index_id == index_id
        and file.feedback_id == feedback_id
        and file.room_id == room_id
    )


def _storage_cleanup(storage: FileStorage) -> Cleanup:
    """失敗した追加学習の実体を消す処理を作る（移植元 `cleanupFailedAdditionalLearning`）。

    こちらの追加学習は検索データを作らないため、保存した実体だけを消す。

    Parameters
    ----------
    storage : FileStorage
        ファイルストレージ。

    Returns
    -------
    Cleanup
        操作を受け取って実体を消す処理。
    """

    async def _cleanup(operation: LearningOperation) -> None:
        """操作の実体を消す。

        Parameters
        ----------
        operation : LearningOperation
            後片付けする操作。
        """
        if operation.cleanup_storage_url is not None:
            await storage.delete(operation.cleanup_storage_url)

    return _cleanup


def _conflict(message: str) -> HTTPException:
    """409 の例外を作る。

    Parameters
    ----------
    message : str
        文言。

    Returns
    -------
    HTTPException
        409 の例外。
    """
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


def _cleanup_pending() -> HTTPException:
    """後片付けが済まないことを表す 503 の例外を作る。

    Returns
    -------
    HTTPException
        503 の例外（文言は `LEARNING_OPERATION_CLEANUP_PENDING`）。
    """
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=CLEANUP_PENDING_ERROR
    )
