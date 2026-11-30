"""インデックスの追加学習と操作ガード。"""

import re
from dataclasses import dataclass
from uuid import UUID
from fastapi import HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core import (
    credit_quota,
    feedback_learning_target,
    file_creation,
)
from app.core.file_storage import FileStorage
from app.models.file import File, FileStatus
from app.models.index import IndexType
from app.models.message import MessageFeedback
from app.models.user import User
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
from app.repositories.index_repository import IndexRepository
from app.repositories.message_feedback_repository import MessageFeedbackRepository
from app.repositories.room_repository import RoomRepository


CLEANUP_PENDING_ERROR = "LEARNING_OPERATION_CLEANUP_PENDING"

UNOBSERVED = "UNOBSERVED"

UNRESOLVED_MESSAGE = "追加学習の実行結果を確認できません。成功照合を行ってください。"

OPERATION_ID_INVALID_MESSAGE = "追加学習の操作 ID の形式が不正です。"

OPERATION_SUBJECT_REQUIRED_MESSAGE = (
    "フィードバック ID またはルーム ID のいずれか一方を指定してください。"
)

OPERATION_NOT_FOUND_MESSAGE = "追加学習操作が存在しません。"

_OPERATION_ID_PATTERN = re.compile(r"[0-9a-f]{32}")

_MAX_ADD_ATTEMPTS = 2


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
    from app.services.index_service import IndexService

    IndexService._validate_learning_source(feedback_id, room_id)

    index = await IndexRepository.find_by_id_and_tenant_id(index_id, tenant_id, session)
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
    room = await RoomRepository.find_by_id_and_tenant_id(room_id, tenant_id, session)
    if room is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="指定されたルームが見つかりません。",
        )
    # 移植元同様、roomId指定時もreferenceの接頭辞は「フィードバック_」のまま
    return None, f"追加学習_ルーム_{room_id}.md", f"フィードバック_{room_id}"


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
    from app.services.index_service import IndexService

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
                raise _conflict("追加学習の操作 ID に紐づくファイルを確認できません。")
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
            await IndexService._complete_pending_cleanup(operation, storage, session)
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
    from app.services.index_service import IndexService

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
    from app.services.index_service import IndexService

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
    from app.services.index_service import IndexService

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
    from app.services.index_service import IndexService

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
        await IndexService._mark_unknown_if_running(tenant_id, operation_id, session)
        raise _conflict(UNRESOLVED_MESSAGE) from None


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
        await FileRepository.find_by_id_and_tenant_id(operation_id, tenant_id, session)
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
    from app.services.index_service import IndexService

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
        await IndexService._mark_unknown_if_running(tenant_id, operation_id, session)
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
