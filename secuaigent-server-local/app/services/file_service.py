"""移植元 FileService（インデックスの学習ファイル管理）の移植。"""

import logging
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from http import HTTPStatus
from typing import Any

from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col

from app.clients.waha_client import SLOT_FILE, SLOT_OUTPUT, WahaClient
from app.core.errors import (
    BadRequestError,
    EntityNotFoundError,
    ResponseStatusError,
)
from app.core.jsonutil import java_split, utcnow
from app.models import File, FilePart, FileStatus
from app.repositories import file_repository, operation_guard_repository
from app.repositories.file_repository import FileSearchCondition
from app.schemas.index import (
    feedback_learning_file_to_dict,
    file_to_dict,
    page_to_dict,
)
from app.schemas.message import UploadedFile
from app.services.waha_session import waha_session

logger = logging.getLogger(__name__)

BOM = "﻿"
LINE_SEPARATOR = "\r\n"
FIELD_SEPARATOR = "\t"
SYNC_PAGE_SIZE = 100
SHORT_ID_LENGTH = 8
ADDITIONAL_LEARNING_SPLIT_LENGTH = "3000"
ADDITIONAL_LEARNING_DISPLAY_NAME = "フィードバック学習"
ADD_FILE_FAILED_MESSAGE = "ファイルの追加に失敗しました。"
DOWNLOAD_FAILED_MESSAGE = "ファイルをダウンロードできません"
FILE_NOT_SPECIFIED_MESSAGE = "ファイルが指定されていません"
USER_ID_NOT_SPECIFIED_MESSAGE = "userId が指定されていません"
DELETE_IDS_FILENAME_PREFIX = "ids"
DELETE_IDS_FILENAME_SUFFIX = ".txt"
UPLOAD_FALLBACK_FILENAME = "file"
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


def _strip_bom(text: str) -> str:
    """先頭の BOM（U+FEFF）を 1 つだけ取り除く。

    Waha! が返す TSV は BOM 付きのことがあり、残っていると先頭行の 1 列目
    （ファイル ID やパス）に混ざるため除く。

    Parameters
    ----------
    text : str
        Waha! から受け取った TSV の本文。

    Returns
    -------
    str
        BOM を除いた文字列。BOM がなければそのまま。
    """
    return text[1:] if text.startswith(BOM) else text


def _strip_quotes(value: str) -> str:
    """移植元の `replaceAll("^\\"|\\"$", "")`（先頭・末尾の引用符を 1 つずつ除去）。

    Parameters
    ----------
    value : str
        TSV の 1 フィールド。

    Returns
    -------
    str
        先頭・末尾の `"` をそれぞれ 1 つまで除いた文字列。
    """
    value = value.removeprefix('"')
    value = value.removesuffix('"')
    return value


def _split_fields(line: str) -> list[str]:
    """TSV の 1 行をタブで分割し、各フィールドの前後の引用符を外す。

    分割は移植元 `String.split` と同じ規則（末尾の空要素を捨てる）で行う。

    Parameters
    ----------
    line : str
        TSV の 1 行。

    Returns
    -------
    list[str]
        フィールドの一覧。
    """
    return [_strip_quotes(f) for f in java_split(line, FIELD_SEPARATOR)]


def _split_path(full_path: str) -> tuple[str | None, str | None]:
    """java.nio.file.Path の getFileName() / getParent() 相当（`/` 区切り）。

    Waha! の同期結果に含まれるパスから、ファイル名と参照元（親ディレクトリ）を
    移植元と同じ結果で取り出すために使う。

    Parameters
    ----------
    full_path : str
        `/` 区切りに正規化したパス。

    Returns
    -------
    tuple[str | None, str | None]
        ファイル名と親ディレクトリ。ルートだけのパスはファイル名が None、
        親がないパスは親が None。
    """
    is_absolute = full_path.startswith("/")
    names = [n for n in full_path.split("/") if n]
    if not names:
        return (None if is_absolute else full_path), None
    file_name = names[-1]
    if len(names) > 1:
        parent = ("/" if is_absolute else "") + "/".join(names[:-1])
    else:
        parent = "/" if is_absolute else None
    return file_name, parent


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


NON_CRLF_LINE_BREAK = re.compile(r"\r(?!\n)|(?<!\r)\n")


class CreateJobKind(StrEnum):
    """学習ジョブの種類（移植元 RegistrationKind）。"""

    # 通常のファイル登録。出力を確認できたあとのセッション終了の失敗は警告にとどめる
    NORMAL = "normal"
    # 差し替え・追加学習。セッション終了の失敗も失敗にする
    STRICT = "strict"


@dataclass
class JobProgress:
    """Waha! にジョブ（学習・削除）の実行を依頼したかの印（移植元 jobRequested）。

    依頼する前の失敗なら Waha! 側では何も起きていないので、同じ操作を安全に再試行できる。
    依頼したあとの失敗は結果が分からないため、再試行させない。
    """

    requested: bool = False


@dataclass(frozen=True)
class FileRegistrationResult:
    """通常のファイル登録の結果。"""

    body: dict[str, Any]
    # Waha! のセッション終了を確認できなかった（登録の出力は確認済みなので、DB には反映済み）
    session_end_unconfirmed: bool


@dataclass(frozen=True)
class CreateJobResult:
    """学習ジョブの結果。"""

    file_id: str
    part_ids: list[str]
    # Waha! のセッション終了を確認できなかった（登録の出力は確認済み）
    session_end_unconfirmed: bool = False


def _parse_create_result(
    tsv_content: str | None, *, validate: bool = False
) -> tuple[str, list[str]]:
    """学習ジョブの結果 TSV から、登録されたファイル ID とパート ID を取り出す。

    各行は「ファイル ID<TAB>パート ID」で、ファイル ID はすべての行で同じため
    最後の行の値を使う（移植元と同じ）。

    Parameters
    ----------
    tsv_content : str | None
        Waha! の出力スロットから取得した TSV。
    validate : bool
        True なら、通常登録の確認として、改行が CRLF 以外（単独の CR・LF）なら失敗にし、
        ファイル ID が空、行ごとのファイル ID が違う、パート ID が空のときも失敗にする。

    Returns
    -------
    tuple[str, list[str]]
        ファイル ID とパート ID の一覧（出現順）。

    Raises
    ------
    RuntimeError
        結果がない・空・列が足りない場合、``validate`` の確認に通らない場合
        （ファイルの追加に失敗したとみなす）。
    """
    if tsv_content is None:
        raise RuntimeError(ADD_FILE_FAILED_MESSAGE)
    if validate and NON_CRLF_LINE_BREAK.search(tsv_content):
        raise RuntimeError(ADD_FILE_FAILED_MESSAGE)
    lines = java_split(_strip_bom(tsv_content), LINE_SEPARATOR)
    if not lines:
        raise RuntimeError(ADD_FILE_FAILED_MESSAGE)
    file_id = ""
    part_ids: list[str] = []
    file_ids_per_line: list[str] = []
    for line in lines:
        fields = _split_fields(line)
        if len(fields) < 2:
            raise RuntimeError(ADD_FILE_FAILED_MESSAGE)
        file_id = fields[0]
        file_ids_per_line.append(fields[0])
        part_ids.append(fields[1])
    if validate and (
        not file_id.strip()
        or any(line_file_id != file_id for line_file_id in file_ids_per_line)
        or any(not part_id.strip() for part_id in part_ids)
    ):
        raise RuntimeError(ADD_FILE_FAILED_MESSAGE)
    return file_id, part_ids


async def _run_waha_create_job(
    waha: WahaClient,
    *,
    service_name: str | None,
    upload: UploadedFile | None,
    split_length: str | None,
    reference: str | None,
    kind: CreateJobKind = CreateJobKind.STRICT,
    progress: JobProgress | None = None,
) -> CreateJobResult:
    """Waha! の学習ジョブを実行し、登録されたファイル ID とパート ID を返す。

    学習ジョブは数分かかることがある。SQLite は書き込みが 1 本しかできないため、
    DB の書き込み（トランザクション）を始める前に呼ぶこと（#251）。
    Waha! のセッションは成否に関わらず終了する。

    Parameters
    ----------
    waha : WahaClient
        Waha! の API クライアント。
    service_name : str | None
        学習（ファイル作成）に使う Waha! のサービス名。
    upload : UploadedFile | None
        学習させるファイル。
    split_length : str | None
        Waha! に渡す分割の長さ。
    reference : str | None
        Waha! に渡す参照元。

    kind : CreateJobKind
        通常登録（NORMAL）は、出力を確認したあとのセッション終了の失敗を警告にとどめる。
    progress : JobProgress | None
        渡されたら、学習ジョブの実行を依頼する直前に ``requested`` を True にする。

    Returns
    -------
    CreateJobResult
        Waha! に登録されたファイル ID・パート ID と、セッション終了を確認できたか。

    Raises
    ------
    BadRequestError
        ファイルが添付されていない場合（Waha! のセッションを作る前に確認する）。
    RuntimeError
        学習ジョブの結果を読み取れない場合。
    """
    # 移植元は未添付だと NullPointerException（500）になるが、入力不備なので 400 で返す。
    # Waha! のセッションを無駄に作らないよう、開始前に確認する
    if upload is None:
        raise BadRequestError(FILE_NOT_SPECIFIED_MESSAGE)
    parsed: tuple[str, list[str]] | None = None
    async with waha_session(waha, "ファイル登録") as handle:
        session_id = handle.id
        await waha.upload_file(
            filename=upload.filename or UPLOAD_FALLBACK_FILENAME,
            content=upload.data,
            slot=SLOT_FILE,
            session_id=session_id,
            content_type=upload.content_type,
        )
        if progress is not None:
            progress.requested = True
        await waha.execute_learning(
            session_id, service_name or "", split_length, reference
        )
        # 完了を確認できなければ例外になり、出力を取得せず、保存もしない
        await waha.get_results(session_id)
        tsv_content = await waha.download_file(session_id, SLOT_OUTPUT)
        if kind == CreateJobKind.NORMAL:
            # セッションを終える前に確認する。確認できたあとの終了の失敗は、登録を取り消さない
            parsed = _parse_create_result(tsv_content, validate=True)
            handle.mark_output_verified()
    if parsed is None:
        parsed = _parse_create_result(tsv_content)
    return CreateJobResult(parsed[0], parsed[1], handle.end_unconfirmed)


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


async def _run_waha_delete_job(
    waha: WahaClient,
    *,
    service_name: str | None,
    part_ids: list[str],
    progress: JobProgress | None = None,
) -> None:
    """Waha! の削除ジョブを実行する。DB の書き込みを始める前に呼ぶこと（#251）。

    削除するパート ID を改行区切りのファイルにしてアップロードし、削除用の
    サービスを実行する。Waha! のセッションは成否に関わらず終了する。

    Parameters
    ----------
    waha : WahaClient
        Waha! の API クライアント。
    service_name : str | None
        削除に使う Waha! のサービス名。
    part_ids : list[str]
        Waha! から削除するパート ID の一覧。
    progress : JobProgress | None
        渡されたら、削除ジョブの実行を依頼する直前に ``requested`` を True にする。
    """
    ids_text = "".join(f"{part_id}\n" for part_id in part_ids)
    async with waha_session(waha, "削除") as handle:
        session_id = handle.id
        await waha.upload_file(
            filename=(
                f"{DELETE_IDS_FILENAME_PREFIX}{uuid.uuid4().hex}"
                f"{DELETE_IDS_FILENAME_SUFFIX}"
            ),
            content=ids_text.encode("utf-8"),
            slot=SLOT_FILE,
            session_id=session_id,
        )
        if progress is not None:
            progress.requested = True
        await waha.execute(session_id, service_name or "")
        # 完了を確認できなければ例外になり、呼び出し側はファイルとチャンクを消さない
        await waha.get_results(session_id)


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


def _build_synced_file(
    fields: list[str], tenant_id: str, user_id: str | None, index_id: str
) -> File:
    """Waha! の同期結果の 1 行から、新しく登録するファイルのエンティティを作る。

    パスのファイル名を名前・表示名、親ディレクトリを参照元にする。取り出せない
    場合は移植元と同じく `ファイル` + ファイル ID の先頭 8 文字で補う。

    Parameters
    ----------
    fields : list[str]
        同期結果の 1 行のフィールド（パス・パート ID・ファイル ID の順）。
    tenant_id : str
        テナント ID。
    user_id : str | None
        登録者のユーザー ID。
    index_id : str
        インデックス ID。

    Returns
    -------
    File
        未保存のファイルのエンティティ。
    """
    file_id = fields[2]
    normalized_path = fields[0].replace('"', "").replace("\\", "/")
    file_name, parent = _split_path(normalized_path)
    short_id = file_id[:SHORT_ID_LENGTH]
    default_name = f"ファイル{short_id}"
    name = file_name if file_name else default_name
    reference = parent if parent else default_name
    return File(
        id=file_id,
        tenant_id=tenant_id,
        name=name,
        display_name=name,
        reference=reference,
        status=int(FileStatus.ENABLE),
        user_id=user_id or "",
        index_id=index_id,
    )


async def sync_files(
    session: AsyncSession,
    waha: WahaClient,
    *,
    sync_service_name: str | None,
    index_id: str,
    tenant_id: str,
    user_id: str | None,
) -> None:
    """Waha! に登録済みのファイルのうち、DB にないものを学習ファイルとして取り込む。

    移植元はページングのループ構造を持つが 1 回で抜けるため、1 ページ分
    （100 件）だけ取得する。既に DB にあるファイルは変更しない。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    waha : WahaClient
        Waha! の API クライアント。
    sync_service_name : str | None
        同期に使う Waha! のサービス名。
    index_id : str
        インデックス ID。
    tenant_id : str
        テナント ID。
    user_id : str | None
        取り込むファイルの登録者のユーザー ID。

    Raises
    ------
    BadRequestError
        新しく取り込むファイルがあるのにユーザー ID が指定されていない場合
        （移植元は NOT NULL 制約で 500 になるが、入力不備のため 400 にする）。
    """
    files: dict[str, File] = {}
    parts: dict[str, list[str]] = {}

    async with waha_session(waha, "同期") as handle:
        session_id = handle.id
        # 移植元はページングのループ構造を持つが、1 回で抜ける実装のため 1 ページ分のみ取得する
        await waha.execute_sync(session_id, sync_service_name or "", 0, SYNC_PAGE_SIZE)
        await waha.get_results(session_id)
        tsv_content = await waha.download_file(session_id, SLOT_OUTPUT)
        if tsv_content is not None:
            for line in java_split(_strip_bom(tsv_content), LINE_SEPARATOR):
                sanitized = line.replace("\n", "").replace("\r", "")
                fields = _split_fields(sanitized)
                file_id = fields[2]
                if file_id not in files:
                    files[file_id] = _build_synced_file(
                        fields, tenant_id, user_id, index_id
                    )
                    parts[file_id] = []
                parts[file_id].append(fields[1])

    existing_ids = await file_repository.find_all_ids(session)
    if user_id is None and any(file_id not in existing_ids for file_id in files):
        # 移植元は登録者が null のまま保存しようとして NOT NULL 制約で失敗する（500）。
        # 新しく登録するファイルがあるときだけ失敗する点は同じにし、400 で返す
        raise BadRequestError(USER_ID_NOT_SPECIFIED_MESSAGE)
    for file_id, file in files.items():
        if file_id in existing_ids:
            continue
        session.add(file)
        await session.flush()
        for part_id in dict.fromkeys(parts[file_id]):
            await _upsert_part(
                session, part_id=part_id, tenant_id=tenant_id, file_id=file_id
            )
    await session.commit()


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

    Raises
    ------
    ResponseStatusError
        同じファイルの削除が実行中か結果不明の場合（409）、Waha! に削除を依頼する前に
        失敗した場合（422。記録を消すので再試行できる）。
    """
    kind = operation_guard_repository.KIND_DELETE
    if not await operation_guard_repository.begin(session, tenant_id, kind, file_id):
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
            raise
        await operation_guard_repository.release(session, tenant_id, kind, file_id)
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

    Raises
    ------
    EntityNotFoundError
        テナント・インデックス内に対象ファイルがない場合（404）。
    ResponseStatusError
        削除が実行中か結果不明（409）、依頼前に失敗した（422）場合。
    """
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
    )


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
