"""Waha! の学習・削除ジョブを実行する。"""

import re
import uuid
from dataclasses import dataclass
from enum import StrEnum

from app.clients.waha_client import SLOT_FILE, SLOT_OUTPUT, WahaClient
from app.core.errors import (
    BadRequestError,
)
from app.core.jsonutil import java_split
from app.schemas.message import UploadedFile
from app.services import file_parsing
from app.services.waha_session import waha_session

_strip_bom = file_parsing._strip_bom
_split_fields = file_parsing._split_fields

LINE_SEPARATOR = "\r\n"

ADD_FILE_FAILED_MESSAGE = "ファイルの追加に失敗しました。"

FILE_NOT_SPECIFIED_MESSAGE = "ファイルが指定されていません"

DELETE_IDS_FILENAME_PREFIX = "ids"

DELETE_IDS_FILENAME_SUFFIX = ".txt"

UPLOAD_FALLBACK_FILENAME = "file"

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
        await waha.execute_deletion(session_id, service_name or "")
        # 完了を確認できなければ例外になり、呼び出し側はファイルとチャンクを消さない
        await waha.get_results(session_id)
