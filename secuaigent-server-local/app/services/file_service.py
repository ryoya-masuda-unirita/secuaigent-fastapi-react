"""移植元 FileService（インデックスの学習ファイル管理）の移植。"""

import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col

from app.clients.waha_client import WahaClient
from app.core.errors import (
    BadRequestError,
    EntityNotFoundError,
)
from app.core.jsonutil import utcnow
from app.models import File, FilePart, FileStatus
from app.repositories import file_repository
from app.repositories.file_repository import FileSearchCondition
from app.schemas.index import (
    file_to_dict,
    page_to_dict,
)
from app.schemas.message import UploadedFile
from app.services import file_jobs, file_learning, file_parsing, file_sync

_strip_bom = file_parsing._strip_bom
_strip_quotes = file_parsing._strip_quotes
_split_fields = file_parsing._split_fields
_split_path = file_parsing._split_path

logger = logging.getLogger(__name__)

BOM = file_parsing.BOM
LINE_SEPARATOR = file_jobs.LINE_SEPARATOR
FIELD_SEPARATOR = file_parsing.FIELD_SEPARATOR
SYNC_PAGE_SIZE = 100
SHORT_ID_LENGTH = 8
ADDITIONAL_LEARNING_SPLIT_LENGTH = "3000"
ADDITIONAL_LEARNING_DISPLAY_NAME = "フィードバック学習"
ADD_FILE_FAILED_MESSAGE = file_jobs.ADD_FILE_FAILED_MESSAGE
DOWNLOAD_FAILED_MESSAGE = "ファイルをダウンロードできません"
FILE_NOT_SPECIFIED_MESSAGE = file_jobs.FILE_NOT_SPECIFIED_MESSAGE
USER_ID_NOT_SPECIFIED_MESSAGE = "userId が指定されていません"
DELETE_IDS_FILENAME_PREFIX = file_jobs.DELETE_IDS_FILENAME_PREFIX
DELETE_IDS_FILENAME_SUFFIX = file_jobs.DELETE_IDS_FILENAME_SUFFIX
UPLOAD_FALLBACK_FILENAME = file_jobs.UPLOAD_FALLBACK_FILENAME
DATE_PARAM_FORMAT = "%Y-%m-%d"
OPERATION_ID_PATTERN = re.compile(r"[0-9a-f]{32}")
INVALID_OPERATION_ID_MESSAGE = "追加学習の操作 ID の形式が不正です。"
LEARNING_SOURCE_MESSAGE = "追加学習のデータソースを1つだけ指定してください。"
DELETION_SERVICE_MESSAGE = "削除サービスを指定してください。"
ADDITIONAL_LEARNING_VALUES_MESSAGE = "追加学習に必要な値を指定してください。"
FILE_NOT_FOUND_MESSAGE = "ファイルが存在しません。"
ADD_IN_PROGRESS_MESSAGE = "追加学習は処理中か結果を確認できません。"
DELETE_IN_PROGRESS_MESSAGE = "このファイルの削除結果を確認できません。"
ADD_NOT_STARTED_MESSAGE = "学習処理を開始できませんでした。再試行してください。"
DELETE_NOT_STARTED_MESSAGE = "削除処理を開始できませんでした。再試行してください。"


def parse_date_param(value: str | None) -> datetime | None:
    """`yyyy-MM-dd` をプロセスのローカルタイムゾーンの 0 時として解釈する。

    移植元は SimpleDateFormat（JVM のタイムゾーン）で解釈していたため、
    コンテナの TZ に合わせる。DB は UTC の naive 値で比較する。

    Parameters
    ----------
    value : str | None
        `yyyy-MM-dd` 形式の日付文字列。

    Returns
    -------
    datetime | None
        ローカル時刻の 0 時を UTC に直した naive な日時。未指定なら None。

    Raises
    ------
    BadRequestError
        日付の形式が正しくない場合（移植元は 500 だが、入力不備のため 400 にする）。
    """
    if value is None:
        return None
    try:
        parsed = datetime.strptime(value, DATE_PARAM_FORMAT)
    except ValueError as e:
        # 移植元は ParseException が未処理で 500 になるが、入力不備なので 400 で返す
        raise BadRequestError(f"日付の形式が正しくありません: {value}") from e
    local_midnight = parsed.astimezone()
    return local_midnight.astimezone(UTC).replace(tzinfo=None)


async def _with_parts(session: AsyncSession, files: list[File]) -> list[dict[str, Any]]:
    """ファイルをパート（Waha! 側の分割断片）付きのレスポンス形式に変換する。

    パートはファイルごとに問い合わせず一括で取得する。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    files : list[File]
        変換するファイル。

    Returns
    -------
    list[dict[str, Any]]
        パート ID を含むファイルのレスポンス（渡した順）。
    """
    parts = await file_repository.find_parts_by_file_ids(session, [f.id for f in files])
    return [file_to_dict(f, parts[f.id]) for f in files]


async def search_files(
    session: AsyncSession, cond: FileSearchCondition, page: int, size: int
) -> dict[str, Any]:
    """条件に合う学習ファイルを 1 ページ分検索し、ページ情報付きで返す。

    page・size は移植元 PageRequest.of と同じく検証し、違反は
    IllegalArgumentException 相当の 400 にする。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    cond : FileSearchCondition
        検索条件。
    page : int
        ページ番号（0 始まり）。
    size : int
        1 ページの件数。

    Returns
    -------
    dict[str, Any]
        移植元の Page と同じ形のレスポンス。

    Raises
    ------
    BadRequestError
        page が負、または size が 1 未満の場合。
    """
    # PageRequest.of と同じ検証（IllegalArgumentException → 400）
    if page < 0:
        raise BadRequestError("Page index must not be less than zero")
    if size < 1:
        raise BadRequestError("Page size must not be less than one")
    files, total = await file_repository.search(session, cond, page * size, size)
    return page_to_dict(await _with_parts(session, files), page, size, total)


NON_CRLF_LINE_BREAK = file_jobs.NON_CRLF_LINE_BREAK


CreateJobKind = file_jobs.CreateJobKind


JobProgress = file_jobs.JobProgress


@dataclass(frozen=True)
class FileRegistrationResult:
    """通常のファイル登録の結果。"""

    body: dict[str, Any]
    # Waha! のセッション終了を確認できなかった（登録の出力は確認済みなので、DB には反映済み）
    session_end_unconfirmed: bool


CreateJobResult = file_jobs.CreateJobResult


_parse_create_result = file_jobs._parse_create_result


_run_waha_create_job = file_jobs._run_waha_create_job


async def _save(
    session: AsyncSession,
    *,
    file_id: str,
    file_name: str | None,
    display_name: str | None,
    reference: str | None,
    user_id: str | None,
    index_id: str,
    part_ids: list[str],
    tenant_id: str,
    feedback_id: str | None,
    room_id: str | None,
    learning_operation_id: str | None = None,
) -> dict[str, Any]:
    """学習ファイルとそのパートを DB に登録・更新してコミットする。

    同じテナントに同じ ID のファイルがあれば上書きし、なければ新規作成する。
    パート ID は重複を除いて上書き保存する。Waha! の処理はこの前に済ませておく
    （#251）。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    file_id : str
        Waha! に登録されたファイル ID。
    file_name : str | None
        ファイル名。None なら空文字列で保存する。
    display_name : str | None
        表示名。
    reference : str | None
        参照元。
    user_id : str | None
        登録者のユーザー ID。新規作成時だけ使う（移植元で updatable=false）。
    index_id : str
        インデックス ID。
    part_ids : list[str]
        Waha! に登録されたパート ID の一覧。
    tenant_id : str
        テナント ID。
    feedback_id : str | None
        追加学習の元になったフィードバック ID。
    room_id : str | None
        追加学習の元になったルーム ID。
    learning_operation_id : str | None
        追加学習の操作 ID。指定があるときだけ記録する（移植元と同じく、ないときは変えない）。

    Returns
    -------
    dict[str, Any]
        保存したファイルのレスポンス（パート ID を含む）。

    Raises
    ------
    BadRequestError
        新規作成なのにユーザー ID が指定されていない場合（移植元は NOT NULL
        制約で 500 になるが、入力不備のため 400 にする）。
    """
    file = await file_repository.find_by_id_and_tenant_id(session, file_id, tenant_id)
    if file is None:
        # user_id は移植元で updatable=false のため、新規作成時にだけ設定する。
        # 未指定だと移植元は NOT NULL 制約で失敗する（500）ため、入力不備の 400 にする
        if user_id is None:
            raise BadRequestError(USER_ID_NOT_SPECIFIED_MESSAGE)
        file = File(
            id=file_id,
            tenant_id=tenant_id,
            name=file_name or "",
            status=int(FileStatus.ENABLE),
            user_id=user_id,
            index_id=index_id,
        )
        session.add(file)
    file.tenant_id = tenant_id
    file.name = file_name or ""
    file.display_name = display_name
    file.reference = reference
    file.index_id = index_id
    file.status = int(FileStatus.ENABLE)
    file.feedback_id = feedback_id
    file.room_id = room_id
    if learning_operation_id is not None:
        file.learning_operation_id = learning_operation_id
    file.touch()
    await session.flush()

    for part_id in dict.fromkeys(part_ids):
        await _upsert_part(
            session, part_id=part_id, tenant_id=tenant_id, file_id=file_id
        )
    await session.commit()
    return (await _with_parts(session, [file]))[0]


async def _upsert_part(
    session: AsyncSession, *, part_id: str, tenant_id: str, file_id: str
) -> None:
    """ファイルのパートを登録し、同じ ID があれば上書きする。

    移植元は JPA の merge（cascade）で保存するため、同じ ID のパートは上書きになる。
    コミットは呼び出し側で行う。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    part_id : str
        パート ID。
    tenant_id : str
        テナント ID。
    file_id : str
        パートが属するファイル ID。
    """
    existing = await session.get(FilePart, part_id)
    if existing is None:
        session.add(FilePart(id=part_id, tenant_id=tenant_id, file_id=file_id))
        return
    existing.tenant_id = tenant_id
    existing.file_id = file_id
    existing.updated_at = utcnow()


async def _find_part_ids(
    session: AsyncSession, file_id: str, index_id: str
) -> list[str]:
    """対象ファイルのパート ID を読み、Waha! を呼ぶ前に DB 接続を手放す。

    Waha! を待つ間（数分）接続を持ち続けないよう読み取りを終え、同じ ID で
    再登録するときに既存扱いされないようセッションからも外す。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    file_id : str
        ファイル ID。
    index_id : str
        インデックス ID。別インデックスのファイルは対象外にする。

    Returns
    -------
    list[str]
        ファイルのパート ID の一覧。

    Raises
    ------
    EntityNotFoundError
        インデックス内に対象ファイルがない場合。
    """
    file = await file_repository.find_by_id_and_index_id(session, file_id, index_id)
    if file is None:
        raise EntityNotFoundError("ファイルが存在しません。")
    parts = (await file_repository.find_parts_by_file_ids(session, [file.id]))[file.id]
    part_ids = [p.id for p in parts]
    # Waha! を待つ間（数分）接続プールの接続を持ち続けないよう、読み取りを終える。
    # 後の DB 更新は ID 条件で行うため、読み込んだオブジェクトは使わない。
    # 同じ ID で再登録するときに既存扱いされないよう、セッションからも外す
    await session.rollback()
    session.expunge_all()
    return part_ids


_run_waha_delete_job = file_jobs._run_waha_delete_job


async def _delete_from_db(
    session: AsyncSession, file_id: str, *, physical_delete: bool
) -> None:
    """DB から物理削除または論理削除する（コミットは呼び出し側で行う）。

    読み込んでから Waha! の処理を待つ間に、別のリクエストが同じファイルを削除して
    いることがある。ORM のオブジェクト経由だと 0 件で StaleDataError（500）になる
    ため、ID 条件の DELETE / UPDATE で更新する。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    file_id : str
        ファイル ID。
    physical_delete : bool
        True ならファイルとパートを削除し、False なら状態を DELETED にする。
    """
    if physical_delete:
        await session.execute(delete(FilePart).where(col(FilePart.file_id) == file_id))
        await session.execute(delete(File).where(col(File.id) == file_id))
    else:
        await session.execute(
            update(File)
            .where(col(File.id) == file_id)
            .values(status=int(FileStatus.DELETED), updated_at=utcnow())
        )


async def create_file(
    session: AsyncSession,
    waha: WahaClient,
    *,
    creation_service_name: str | None,
    name: str | None,
    display_name: str | None,
    reference: str | None,
    user_id: str | None,
    index_id: str,
    upload: UploadedFile | None,
    split_length: str | None,
    tenant_id: str,
) -> "FileRegistrationResult":
    """ファイルを Waha! で学習させ、学習ファイルとして登録する。

    Waha! の学習ジョブを先に済ませてから DB に保存する（#251）。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    waha : WahaClient
        Waha! の API クライアント。
    creation_service_name : str | None
        学習に使う Waha! のサービス名。
    name : str | None
        ファイル名。
    display_name : str | None
        表示名。
    reference : str | None
        参照元。
    user_id : str | None
        登録者のユーザー ID。
    index_id : str
        インデックス ID。
    upload : UploadedFile | None
        学習させるファイル。
    split_length : str | None
        Waha! に渡す分割の長さ。
    tenant_id : str
        テナント ID。

    Returns
    -------
    FileRegistrationResult
        登録したファイルのレスポンス（パート ID を含む）と、Waha! のセッション終了を
        確認できなかったか（確認できなくても、登録の出力を確認済みなら DB に反映する）。

    Raises
    ------
    BadRequestError
        ファイルやユーザー ID が指定されていない場合。
    RuntimeError
        学習ジョブの結果を読み取れない場合。
    """
    job = await _run_waha_create_job(
        waha,
        service_name=creation_service_name,
        upload=upload,
        split_length=split_length,
        reference=reference,
        kind=CreateJobKind.NORMAL,
    )
    body = await _save(
        session,
        file_id=job.file_id,
        file_name=name,
        display_name=display_name,
        reference=reference,
        user_id=user_id,
        index_id=index_id,
        part_ids=job.part_ids,
        tenant_id=tenant_id,
        feedback_id=None,
        room_id=None,
    )
    return FileRegistrationResult(body, job.session_end_unconfirmed)


async def update_file(
    session: AsyncSession,
    waha: WahaClient,
    *,
    creation_service_name: str | None,
    deletion_service_name: str | None,
    file_id: str,
    name: str | None,
    display_name: str | None,
    reference: str | None,
    user_id: str | None,
    index_id: str,
    upload: UploadedFile | None,
    split_length: str | None,
    tenant_id: str,
) -> dict[str, Any]:
    """学習ファイルを更新する。ファイルの差し替えがあれば Waha! で学習し直す。

    ファイルが添付されていなければ、表示名・参照元のうち指定されたものだけを
    更新する（移植元 getReferenceById と同じくインデックス・テナントは見ない）。
    差し替える場合は、Waha! の旧データ削除と再学習を先に済ませ、DB の削除・保存は
    最後に 1 回のトランザクションで行う。SQLite で書き込みを長時間止めないための
    順序で（#251）、Waha! が途中で失敗した場合は DB を変更しない。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    waha : WahaClient
        Waha! の API クライアント。
    creation_service_name : str | None
        学習に使う Waha! のサービス名。
    deletion_service_name : str | None
        旧データの削除に使う Waha! のサービス名。
    file_id : str
        更新するファイル ID。
    name : str | None
        ファイル名。
    display_name : str | None
        表示名。
    reference : str | None
        参照元。
    user_id : str | None
        登録者のユーザー ID。
    index_id : str
        インデックス ID。
    upload : UploadedFile | None
        差し替えるファイル。None や空なら差し替えない。
    split_length : str | None
        Waha! に渡す分割の長さ。
    tenant_id : str
        テナント ID。

    Returns
    -------
    dict[str, Any]
        更新後のファイルのレスポンス（パート ID を含む）。差し替えた場合は
        Waha! が新しく採番したファイル ID になる。

    Raises
    ------
    EntityNotFoundError
        更新するファイルがない場合。
    BadRequestError
        差し替え時に新規登録となり、ユーザー ID が指定されていない場合。
    RuntimeError
        学習ジョブの結果を読み取れない場合。
    """
    if upload is None or upload.is_empty():
        # 移植元は getReferenceById で取得するため、インデックス・テナントは見ない
        file = await file_repository.find_by_id(session, file_id)
        if file is None:
            raise EntityNotFoundError("ファイルが存在しません。")
        if display_name is not None:
            file.display_name = display_name
        if reference is not None:
            file.reference = reference
        file.touch()
        await session.commit()
        return (await _with_parts(session, [file]))[0]

    # ファイルを差し替える場合は、Waha! 側の旧データを削除してから登録し直す。
    # 移植元は 1 つのトランザクションで Waha! の削除・登録を待つが、SQLite では
    # その間ほかの書き込みがすべて止まる（#251）。Waha! の処理を先に済ませ、
    # DB の削除・保存は最後に 1 回のトランザクションで行う。Waha! が途中で
    # 失敗した場合は DB を変更しない（移植元がロールバックした後と同じ状態）
    old_part_ids = await _find_part_ids(session, file_id, index_id)
    await _run_waha_delete_job(
        waha, service_name=deletion_service_name, part_ids=old_part_ids
    )
    job = await _run_waha_create_job(
        waha,
        service_name=creation_service_name,
        upload=upload,
        split_length=split_length,
        reference=reference,
    )
    await _delete_from_db(session, file_id, physical_delete=True)
    return await _save(
        session,
        file_id=job.file_id,
        file_name=name,
        display_name=display_name,
        reference=reference,
        user_id=user_id,
        index_id=index_id,
        part_ids=job.part_ids,
        tenant_id=tenant_id,
        feedback_id=None,
        room_id=None,
    )


async def delete_file(
    session: AsyncSession,
    waha: WahaClient,
    *,
    deletion_service_name: str | None,
    file_id: str,
    index_id: str,
    physical_delete: bool,
) -> None:
    """学習ファイルを Waha! と DB から削除する。

    移植元は Waha! のセッション終了の失敗でもロールバックするため、DB は
    Waha! の処理をすべて終えてから更新する。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    waha : WahaClient
        Waha! の API クライアント。
    deletion_service_name : str | None
        削除に使う Waha! のサービス名。
    file_id : str
        削除するファイル ID。
    index_id : str
        インデックス ID。
    physical_delete : bool
        True なら DB から削除し、False なら状態を DELETED にする（論理削除）。

    Raises
    ------
    EntityNotFoundError
        インデックス内に対象ファイルがない場合。
    """
    part_ids = await _find_part_ids(session, file_id, index_id)
    # 移植元は end_session の失敗でもロールバックするため、DB は Waha! の処理を
    # すべて終えてから更新する
    await _run_waha_delete_job(
        waha, service_name=deletion_service_name, part_ids=part_ids
    )
    await _delete_from_db(session, file_id, physical_delete=physical_delete)
    await session.commit()


_build_synced_file = file_sync._build_synced_file


sync_files = file_sync.sync_files


def has_text(value: str | None) -> bool:
    """値が空白以外の文字を含むか（移植元 hasText）。

    Parameters
    ----------
    value : str | None
        確かめる値。

    Returns
    -------
    bool
        None・空文字・空白だけでなければ True。
    """
    return value is not None and bool(value.strip())


def require_exactly_one_learning_source(
    feedback_id: str | None, room_id: str | None
) -> None:
    """学習元（フィードバックかルーム）がちょうど 1 つ指定されているかを確かめる。

    Parameters
    ----------
    feedback_id : str | None
        フィードバック ID。
    room_id : str | None
        ルーム ID。

    Raises
    ------
    BadRequestError
        どちらも指定がない、または両方指定されている場合（400）。
    """
    if has_text(feedback_id) == has_text(room_id):
        raise BadRequestError(LEARNING_SOURCE_MESSAGE)


validate_operation_id = file_learning.validate_operation_id


additional_learning = file_learning.additional_learning


additional_learning_with_operation_guard = (
    file_learning.additional_learning_with_operation_guard
)


is_file_deleted = file_learning.is_file_deleted


list_feedback_learning_files = file_learning.list_feedback_learning_files


_find_feedback_learning_part_ids = file_learning._find_feedback_learning_part_ids


delete_feedback_learning_file = file_learning.delete_feedback_learning_file


_delete_with_operation_guard = file_learning._delete_with_operation_guard


delete_feedback_learning_file_with_retry = (
    file_learning.delete_feedback_learning_file_with_retry
)


delete_file_with_retry = file_learning.delete_file_with_retry


def download_file() -> None:
    """ファイルのダウンロード。移植元も未実装（Waha! からの取り出しが TODO）で、常に RuntimeException を投げる。

    このリポジトリの未実装ではなく、移植元と同じ挙動のまま。応答は 500 の ``RuntimeError``
    （501 にはしていない）。

    Raises
    ------
    RuntimeError
        常に送出する（ファイルをダウンロードできない）。
    """
    raise RuntimeError(DOWNLOAD_FAILED_MESSAGE)
