"""追加学習と削除の再試行処理。"""

from http import HTTPStatus
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.waha_client import WahaClient
from app.core.errors import (
    BadRequestError,
    EntityNotFoundError,
    ResponseStatusError,
    WahaJobFailedError,
)
from app.models import FileStatus
from app.repositories import file_repository, operation_guard_repository
from app.schemas.index import (
    feedback_learning_file_to_dict,
)
from app.schemas.message import UploadedFile
from app.services.deletion_retry import DeletionRetryPolicy


def validate_operation_id(operation_id: str) -> None:
    """追加学習の操作 ID が 32 桁の小文字 16 進かを確かめる。

    Parameters
    ----------
    operation_id : str
        操作 ID。

    Raises
    ------
    BadRequestError
        形式が違う場合（400）。
    """
    from app.services.file_service import (
        INVALID_OPERATION_ID_MESSAGE,
        OPERATION_ID_PATTERN,
    )

    if OPERATION_ID_PATTERN.fullmatch(operation_id) is None:
        raise BadRequestError(INVALID_OPERATION_ID_MESSAGE)


async def additional_learning(
    session: AsyncSession,
    waha: WahaClient,
    *,
    creation_service_name: str | None,
    index_id: str,
    feedback_id: str | None,
    room_id: str | None,
    user_id: str | None,
    tenant_id: str,
    content: UploadedFile | None,
    operation_id: str | None = None,
) -> dict[str, Any]:
    """フィードバックまたはルームの会話を Waha! で追加学習させ、学習ファイルとして登録する。

    フィードバック ID なら特定の質問と回答の組、ルーム ID ならルーム内の全メッセージを
    学習する。どちらか一方だけを指定する必要がある。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    waha : WahaClient
        Waha! の API クライアント。
    creation_service_name : str | None
        学習に使う Waha! のサービス名。
    index_id : str
        インデックス ID。
    feedback_id : str | None
        学習するフィードバックの ID。
    room_id : str | None
        学習するルームの ID。
    user_id : str | None
        登録者のユーザー ID。
    tenant_id : str
        テナント ID。
    content : UploadedFile | None
        学習させる内容（Markdown）。
    operation_id : str | None
        追加学習の操作 ID。指定があれば学習ファイルに記録する。

    Returns
    -------
    dict[str, Any]
        登録した学習ファイル（移植元 FeedbackLearningFileResponseDTO の形）。

    Raises
    ------
    BadRequestError
        フィードバック ID とルーム ID が両方とも未指定・両方とも指定されている場合や、
        内容・ユーザー ID が指定されていない場合。
    ResponseStatusError
        操作 ID があり、Waha! にジョブを依頼する前に失敗した場合（422。再試行できる）。
    RuntimeError
        学習ジョブの結果を読み取れない場合。
    """
    from app.services.file_service import (
        ADD_FILE_FAILED_MESSAGE,
        ADD_NOT_STARTED_MESSAGE,
        ADDITIONAL_LEARNING_DISPLAY_NAME,
        ADDITIONAL_LEARNING_SPLIT_LENGTH,
        JobProgress,
        _run_waha_create_job,
        _save,
    )

    # feedbackId: 特定の質問回答のペアを学習する / roomId: ルーム内の全メッセージを学習する
    not_specified = feedback_id is None and room_id is None
    confused = feedback_id is not None and room_id is not None
    if not_specified or confused:
        raise BadRequestError("追加学習のデータソースが正しく指定されていません。")
    if feedback_id is not None:
        file_name = f"追加学習_{feedback_id}.md"
        reference = f"フィードバック_{feedback_id}"
    else:
        file_name = f"追加学習_ルーム_{room_id}.md"
        reference = f"フィードバック_{room_id}"
    progress = JobProgress()
    try:
        job = await _run_waha_create_job(
            waha,
            service_name=creation_service_name,
            upload=content,
            split_length=ADDITIONAL_LEARNING_SPLIT_LENGTH,
            reference=reference,
            progress=progress,
        )
    except BadRequestError:
        raise
    except Exception as e:
        # 依頼する前の失敗なら、Waha! では何も起きていない。操作 ID があるときは
        # 呼び出し側が同じ操作 ID で再試行できるよう 422 で伝える（移植元と同じ）
        if operation_id is not None and not progress.requested:
            raise ResponseStatusError(
                HTTPStatus.UNPROCESSABLE_ENTITY, ADD_NOT_STARTED_MESSAGE
            ) from e
        raise
    await _save(
        session,
        file_id=job.file_id,
        file_name=file_name,
        display_name=ADDITIONAL_LEARNING_DISPLAY_NAME,
        reference=reference,
        user_id=user_id,
        index_id=index_id,
        part_ids=job.part_ids,
        tenant_id=tenant_id,
        feedback_id=feedback_id,
        room_id=room_id,
        learning_operation_id=operation_id,
    )
    saved = await file_repository.find_by_id(session, job.file_id)
    if saved is None:
        raise RuntimeError(ADD_FILE_FAILED_MESSAGE)
    return feedback_learning_file_to_dict(saved)


async def additional_learning_with_operation_guard(
    session: AsyncSession,
    waha: WahaClient,
    *,
    creation_service_name: str | None,
    index_id: str,
    feedback_id: str | None,
    room_id: str | None,
    user_id: str | None,
    tenant_id: str,
    content: UploadedFile | None,
    operation_id: str,
) -> dict[str, Any]:
    """操作 ID ごとに一度だけ追加学習を実行する（移植元 additionalLearningWithOperationGuard）。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    waha : WahaClient
        Waha! の API クライアント。
    creation_service_name : str | None
        学習に使う Waha! のサービス名。必須。
    index_id : str
        インデックス ID。
    feedback_id : str | None
        学習するフィードバックの ID。``room_id`` とどちらか一方を指定する。
    room_id : str | None
        学習するルームの ID。
    user_id : str | None
        登録者のユーザー ID。必須。
    tenant_id : str
        テナント ID。
    content : UploadedFile | None
        学習させる内容。必須。
    operation_id : str
        操作 ID（32 桁の小文字 16 進）。

    Returns
    -------
    dict[str, Any]
        登録した学習ファイル。

    Raises
    ------
    BadRequestError
        操作 ID の形式・必須の値・学習元の指定が正しくない場合（400）。
    ResponseStatusError
        同じ操作がすでに実行中か結果不明の場合（409）、Waha! にジョブを依頼する前に
        失敗した場合（422。記録を消すので、同じ操作 ID で再試行できる）。
    """
    from app.services.file_service import (
        ADD_IN_PROGRESS_MESSAGE,
        ADDITIONAL_LEARNING_VALUES_MESSAGE,
        has_text,
        require_exactly_one_learning_source,
    )

    validate_operation_id(operation_id)
    if (
        not has_text(creation_service_name)
        or not has_text(user_id)
        or content is None
        or content.is_empty()
    ):
        raise BadRequestError(ADDITIONAL_LEARNING_VALUES_MESSAGE)
    require_exactly_one_learning_source(feedback_id, room_id)
    kind = operation_guard_repository.KIND_ADD
    if not await operation_guard_repository.begin(
        session, tenant_id, kind, operation_id
    ):
        raise ResponseStatusError(HTTPStatus.CONFLICT, ADD_IN_PROGRESS_MESSAGE)
    try:
        return await additional_learning(
            session,
            waha,
            creation_service_name=creation_service_name,
            index_id=index_id,
            feedback_id=feedback_id,
            room_id=room_id,
            user_id=user_id,
            tenant_id=tenant_id,
            content=content,
            operation_id=operation_id,
        )
    except ResponseStatusError as e:
        if e.status_code == HTTPStatus.UNPROCESSABLE_ENTITY:
            await operation_guard_repository.release(
                session, tenant_id, kind, operation_id
            )
        raise


async def is_file_deleted(
    session: AsyncSession, tenant_id: str, index_id: str, file_id: str
) -> bool:
    """ファイルが削除済みかを返す。見つからなければ削除済みとみなす。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    tenant_id : str
        テナント ID。
    index_id : str
        インデックス ID。
    file_id : str
        ファイル ID。

    Returns
    -------
    bool
        論理削除済み、または存在しなければ True。
    """
    file = await file_repository.find_by_id_and_tenant_id_and_index_id(
        session, file_id, tenant_id, index_id
    )
    return file is None or file.status == int(FileStatus.DELETED)


async def list_feedback_learning_files(
    session: AsyncSession,
    *,
    tenant_id: str,
    index_id: str,
    feedback_id: str | None,
    room_id: str | None,
) -> list[dict[str, Any]]:
    """学習元に紐づく、削除されていない学習ファイルを返す。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    tenant_id : str
        テナント ID。
    index_id : str
        インデックス ID。
    feedback_id : str | None
        フィードバック ID。``room_id`` とどちらか一方を指定する。
    room_id : str | None
        ルーム ID。

    Returns
    -------
    list[dict[str, Any]]
        学習ファイルの一覧（移植元 FeedbackLearningFileResponseDTO の形）。

    Raises
    ------
    BadRequestError
        学習元の指定が正しくない場合（400）。
    """
    from app.services.file_service import has_text, require_exactly_one_learning_source

    require_exactly_one_learning_source(feedback_id, room_id)
    files = await file_repository.find_feedback_learning_files(
        session,
        tenant_id,
        index_id,
        feedback_id if has_text(feedback_id) else None,
        room_id,
    )
    return [feedback_learning_file_to_dict(f) for f in files]


async def _find_feedback_learning_part_ids(
    session: AsyncSession,
    *,
    file_id: str,
    tenant_id: str,
    index_id: str,
    feedback_id: str | None,
    room_id: str | None,
) -> list[str] | None:
    """解除する学習ファイルのパート ID を読み、Waha! を呼ぶ前に DB 接続を手放す。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    file_id : str
        ファイル ID。
    tenant_id : str
        テナント ID。
    index_id : str
        インデックス ID。
    feedback_id : str | None
        フィードバック ID。``room_id`` とどちらか一方を指定する。
    room_id : str | None
        ルーム ID。

    Returns
    -------
    list[str] | None
        パート ID の一覧。すでに削除済みなら None（Waha! を呼ばずに成功させる）。

    Raises
    ------
    BadRequestError
        学習元の指定が正しくない場合（400）。
    EntityNotFoundError
        テナント・インデックス・学習元が一致するファイルがない場合（404）。
    """
    from app.services.file_service import (
        FILE_NOT_FOUND_MESSAGE,
        has_text,
        require_exactly_one_learning_source,
    )

    require_exactly_one_learning_source(feedback_id, room_id)
    file = await file_repository.find_feedback_learning_file(
        session,
        file_id,
        tenant_id,
        index_id,
        feedback_id if has_text(feedback_id) else None,
        room_id,
    )
    if file is None:
        raise EntityNotFoundError(FILE_NOT_FOUND_MESSAGE)
    if file.status == int(FileStatus.DELETED):
        await session.rollback()
        return None
    parts = (await file_repository.find_parts_by_file_ids(session, [file.id]))[file.id]
    part_ids = [p.id for p in parts]
    # Waha! を待つ間に接続を持ち続けないよう、読み取りを終える（_find_part_ids と同じ）
    await session.rollback()
    session.expunge_all()
    return part_ids


async def delete_feedback_learning_file(
    session: AsyncSession,
    waha: WahaClient,
    *,
    deletion_service_name: str | None,
    file_id: str,
    index_id: str,
    tenant_id: str,
    feedback_id: str | None,
    room_id: str | None,
) -> None:
    """学習元に紐づく学習ファイルの学習を解除する（論理削除）。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    waha : WahaClient
        Waha! の API クライアント。
    deletion_service_name : str | None
        削除に使う Waha! のサービス名。
    file_id : str
        ファイル ID。
    index_id : str
        インデックス ID。
    tenant_id : str
        テナント ID。
    feedback_id : str | None
        フィードバック ID。``room_id`` とどちらか一方を指定する。
    room_id : str | None
        ルーム ID。

    Raises
    ------
    BadRequestError
        学習元の指定が正しくない場合（400）。
    EntityNotFoundError
        対象のファイルがない場合（404）。
    """
    from app.services.file_service import _delete_from_db, _run_waha_delete_job

    part_ids = await _find_feedback_learning_part_ids(
        session,
        file_id=file_id,
        tenant_id=tenant_id,
        index_id=index_id,
        feedback_id=feedback_id,
        room_id=room_id,
    )
    if part_ids is None:
        return
    await _run_waha_delete_job(
        waha, service_name=deletion_service_name, part_ids=part_ids
    )
    await _delete_from_db(session, file_id, physical_delete=False)
    await session.commit()


async def _delete_with_operation_guard(
    session: AsyncSession,
    waha: WahaClient,
    *,
    deletion_service_name: str | None,
    file_id: str,
    tenant_id: str,
    part_ids: list[str],
    physical_delete: bool,
    index_id: str,
    retry_policy: DeletionRetryPolicy,
) -> None:
    """ファイルごとに一度だけ Waha! の削除を実行する（移植元 runWahaServiceToDeleteFileWithRetry）。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。読み取りは終えておくこと。
    waha : WahaClient
        Waha! の API クライアント。
    deletion_service_name : str | None
        削除に使う Waha! のサービス名。
    file_id : str
        ファイル ID（操作 ID として使う）。
    tenant_id : str
        テナント ID。
    part_ids : list[str]
        Waha! から削除するパート ID。
    physical_delete : bool
        True なら DB から削除し、False なら論理削除する。
    index_id : str
        削除対象のインデックスID。
    retry_policy : DeletionRetryPolicy
        確定失敗後に再試行できる対象を決めるポリシー。

    Raises
    ------
    ResponseStatusError
        同じファイルの削除が実行中か結果不明の場合（409）、Waha! に削除を依頼する前に
        失敗した場合（422。記録を消すので再試行できる）。
    """
    from app.services.file_service import (
        DELETE_IN_PROGRESS_MESSAGE,
        DELETE_NOT_STARTED_MESSAGE,
        JobProgress,
        _delete_from_db,
        _run_waha_delete_job,
    )

    kind = operation_guard_repository.KIND_DELETE
    retry_target = retry_policy.target_for(
        deletion_service_name, index_id, physical_delete, part_ids
    )
    first_attempt = await operation_guard_repository.begin(
        session, tenant_id, kind, file_id
    )
    if not first_attempt and (
        retry_target is None
        or not await operation_guard_repository.claim_deletion_retry(
            session, tenant_id, file_id, retry_target
        )
    ):
        raise ResponseStatusError(HTTPStatus.CONFLICT, DELETE_IN_PROGRESS_MESSAGE)
    progress = JobProgress()
    try:
        await _run_waha_delete_job(
            waha,
            service_name=deletion_service_name,
            part_ids=part_ids,
            progress=progress,
        )
    except Exception as e:
        # 依頼したあとの失敗は結果が分からないので、記録を残して再実行を止める
        if progress.requested:
            if (
                retry_target is not None
                and isinstance(e, WahaJobFailedError)
                and not e.session_end_failed
            ):
                await operation_guard_repository.mark_deletion_retryable(
                    session, tenant_id, file_id, retry_target
                )
            raise
        if first_attempt:
            await operation_guard_repository.release(session, tenant_id, kind, file_id)
        elif retry_target is not None:
            await operation_guard_repository.mark_deletion_retryable(
                session, tenant_id, file_id, retry_target
            )
        raise ResponseStatusError(
            HTTPStatus.UNPROCESSABLE_ENTITY, DELETE_NOT_STARTED_MESSAGE
        ) from e
    await _delete_from_db(session, file_id, physical_delete=physical_delete)
    await session.commit()


async def delete_feedback_learning_file_with_retry(
    session: AsyncSession,
    waha: WahaClient,
    *,
    deletion_service_name: str | None,
    file_id: str,
    index_id: str,
    tenant_id: str,
    feedback_id: str | None,
    room_id: str | None,
    retry_policy: DeletionRetryPolicy,
) -> None:
    """学習ファイルの解除を、二重実行を防いで行う（再試行できる版）。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    waha : WahaClient
        Waha! の API クライアント。
    deletion_service_name : str | None
        削除に使う Waha! のサービス名。
    file_id : str
        ファイル ID。
    index_id : str
        インデックス ID。
    tenant_id : str
        テナント ID。
    feedback_id : str | None
        フィードバック ID。``room_id`` とどちらか一方を指定する。
    room_id : str | None
        ルーム ID。
    retry_policy : DeletionRetryPolicy
        削除再試行ポリシー。

    Raises
    ------
    BadRequestError
        学習元の指定が正しくない場合（400）。
    EntityNotFoundError
        対象のファイルがない場合（404）。
    ResponseStatusError
        削除が実行中か結果不明（409）、依頼前に失敗した（422）場合。
    """
    part_ids = await _find_feedback_learning_part_ids(
        session,
        file_id=file_id,
        tenant_id=tenant_id,
        index_id=index_id,
        feedback_id=feedback_id,
        room_id=room_id,
    )
    if part_ids is None:
        return
    await _delete_with_operation_guard(
        session,
        waha,
        deletion_service_name=deletion_service_name,
        file_id=file_id,
        tenant_id=tenant_id,
        part_ids=part_ids,
        physical_delete=False,
        index_id=index_id,
        retry_policy=retry_policy,
    )


async def delete_file_with_retry(
    session: AsyncSession,
    waha: WahaClient,
    *,
    deletion_service_name: str | None,
    file_id: str,
    index_id: str,
    tenant_id: str,
    physical_delete: bool,
    retry_policy: DeletionRetryPolicy,
) -> None:
    """学習ファイルの削除を、二重実行を防いで行う（移植元 deleteFileWithRetry）。

    すでに論理削除済みなら Waha! を呼ばず、物理削除の指定があれば DB から消すだけにする。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    waha : WahaClient
        Waha! の API クライアント。
    deletion_service_name : str | None
        削除に使う Waha! のサービス名。
    file_id : str
        ファイル ID。
    index_id : str
        インデックス ID。
    tenant_id : str
        テナント ID。
    physical_delete : bool
        True なら DB から削除し、False なら論理削除する。
    retry_policy : DeletionRetryPolicy
        削除再試行ポリシー。

    Raises
    ------
    EntityNotFoundError
        テナント・インデックス内に対象ファイルがない場合（404）。
    ResponseStatusError
        削除が実行中か結果不明（409）、依頼前に失敗した（422）場合。
    """
    from app.services.file_service import FILE_NOT_FOUND_MESSAGE, _delete_from_db

    file = await file_repository.find_by_id_and_tenant_id_and_index_id(
        session, file_id, tenant_id, index_id
    )
    if file is None:
        raise EntityNotFoundError(FILE_NOT_FOUND_MESSAGE)
    if file.status == int(FileStatus.DELETED):
        if physical_delete:
            await _delete_from_db(session, file_id, physical_delete=True)
            await session.commit()
        else:
            await session.rollback()
        return
    parts = (await file_repository.find_parts_by_file_ids(session, [file.id]))[file.id]
    part_ids = [p.id for p in parts]
    await session.rollback()
    session.expunge_all()
    await _delete_with_operation_guard(
        session,
        waha,
        deletion_service_name=deletion_service_name,
        file_id=file_id,
        tenant_id=tenant_id,
        part_ids=part_ids,
        physical_delete=physical_delete,
        index_id=index_id,
        retry_policy=retry_policy,
    )
