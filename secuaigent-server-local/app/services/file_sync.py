"""Waha! の登録済みファイルを同期する。"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.waha_client import SLOT_OUTPUT, WahaClient
from app.core.errors import (
    BadRequestError,
)
from app.core.jsonutil import java_split
from app.models import File, FileStatus
from app.repositories import file_repository
from app.services import file_parsing
from app.services.waha_session import waha_session

_split_path = file_parsing._split_path
_strip_bom = file_parsing._strip_bom
_split_fields = file_parsing._split_fields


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
    from app.services.file_service import SHORT_ID_LENGTH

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
    from app.services.file_service import (
        LINE_SEPARATOR,
        SYNC_PAGE_SIZE,
        USER_ID_NOT_SPECIFIED_MESSAGE,
        _upsert_part,
    )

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
