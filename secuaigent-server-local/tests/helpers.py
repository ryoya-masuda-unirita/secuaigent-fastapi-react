"""複数のテストファイルで使うテストの部品。

テストファイル同士で import しないよう、学習ファイル API・メッセージのストリームの
テストで共通に使う定数・関数もここに置く。
"""

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.models import File, FilePart, FileStatus, MessageContent, MessageContentFile
from app.services.message_content_stream_service import MessageContentStreamService
from tests.conftest import FakeNawApiClient, FakeWahaClient

# 学習ファイル API のテストで使う、インデックスのパスとテナントのヘッダー

BASE = "/api/admin/indexes/idx-1"
TENANT = {"X-Tenant-ID": "tenant-1"}
# メッセージのストリームのテストで使う、API のパスと textData
CONTENT_URL = "/api/messages/content"
TEXT_DATA = {
    "assistantId": "svc",
    "messageId": "msg-1",
    "userInput": "質問",
    "accessToken": "token-abc",
    "tenantId": "tenant-1",
}


def multipart_files(
    text_data: dict[str, Any],
    attachments: list[tuple[str, bytes, str]] | None = None,
    history_attachments: list[tuple[str, bytes, str]] | None = None,
) -> list[tuple[str, tuple[str, bytes, str]]]:
    """ブラウザと同じく textData を application/json の Blob として送る multipart を作る。

    フロントは textData を JSON の Blob として送るため、テストでもファイル名 "blob"・
    Content-Type application/json のパートにして、サーバーの受け取り方を本番と揃える。

    Parameters
    ----------
    text_data : dict[str, Any]
        textData パートに入れるリクエスト本文。
    attachments : list[tuple[str, bytes, str]] | None
        attachmentFiles パートに入れる (ファイル名, 中身, Content-Type) のリスト。
    history_attachments : list[tuple[str, bytes, str]] | None
        historyAttachmentFiles パートに入れる (ファイル名, 中身, Content-Type) のリスト。

    Returns
    -------
    list[tuple[str, tuple[str, bytes, str]]]
        httpx の files 引数にそのまま渡せる multipart のパート一覧。
    """
    files: list[tuple[str, tuple[str, bytes, str]]] = [
        (
            "textData",
            ("blob", json.dumps(text_data).encode("utf-8"), "application/json"),
        )
    ]
    for name, data, content_type in attachments or []:
        files.append(("attachmentFiles", (name, data, content_type)))
    for name, data, content_type in history_attachments or []:
        files.append(("historyAttachmentFiles", (name, data, content_type)))
    return files


async def insert_message_content(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    content_id: str,
    message_id: str,
    answer: str = "既存の回答",
    file_paths: str | None = None,
    attachments: list[tuple[str, str, bytes]] | None = None,
) -> None:
    """過去の質問・回答として、完了済み（status=OK）のメッセージ内容を DB に入れる。

    履歴を引き継ぐ処理のテストで、前回の回答や添付ファイルが既にある状態を作るため。
    添付ファイルの ID は content_id から作り、ID の長さの上限に収める。

    Parameters
    ----------
    session_factory : async_sessionmaker[AsyncSession]
        テスト用 DB のセッションファクトリ。
    content_id : str
        メッセージ内容の ID。
    message_id : str
        紐づけるメッセージ ID。
    answer : str
        保存する回答。
    file_paths : str | None
        保存するファイルパス（JSON 文字列）。
    attachments : list[tuple[str, str, bytes]] | None
        添付ファイルの (ファイル名, Content-Type, 中身) のリスト。
    """
    async with session_factory() as session:
        session.add(
            MessageContent(
                id=content_id,
                message_id=message_id,
                status="OK",
                question="既存の質問",
                answer=answer,
                context="既存のコンテキスト",
                file_paths=file_paths,
            )
        )
        await session.flush()
        for index, (name, content_type, data) in enumerate(attachments or []):
            session.add(
                MessageContentFile(
                    id=f"{content_id[:28]}f{index:03d}",
                    message_content_id=content_id,
                    name=name,
                    type=content_type,
                    data=data,
                )
            )
        await session.commit()


def parse_sse(body: str) -> list[dict[str, Any]]:
    """`data:{json}` + 空行の SSE を JSON のリストにする。

    移植元に合わせて `data:` の直後に空白を入れない形式になっていることも同時に検証する。

    Parameters
    ----------
    body : str
        SSE のレスポンス本文。

    Returns
    -------
    list[dict[str, Any]]
        イベントごとの JSON。
    """
    events: list[dict[str, Any]] = []
    for block in body.split("\n\n"):
        if not block:
            continue
        assert block.startswith("data:"), block
        assert not block.startswith("data: "), "data: の後ろに空白を入れない"
        events.append(json.loads(block[len("data:") :]))
    return events


async def insert_file(
    session_factory: async_sessionmaker[AsyncSession],
    file_id: str,
    *,
    tenant_id: str = "tenant-1",
    index_id: str = "idx-1",
    display_name: str = "表示名",
    user_id: str = "user-1",
    status: FileStatus = FileStatus.ENABLE,
    updated_at: datetime | None = None,
    part_ids: list[str] | None = None,
) -> None:
    """学習ファイルとそのパートを、Waha! を通さず DB に直接入れる。

    更新・削除・同期のテストで、既に登録済みのファイルがある状態を作るため。

    Parameters
    ----------
    session_factory : async_sessionmaker[AsyncSession]
        テスト用 DB のセッションファクトリ。
    file_id : str
        ファイル ID。ファイル名は "{file_id}.txt" になる。
    tenant_id : str
        テナント ID。
    index_id : str
        インデックス ID。
    display_name : str
        表示名。
    user_id : str
        登録者のユーザー ID。
    status : FileStatus
        ファイルの状態。
    updated_at : datetime | None
        更新日時。None なら自動で入る現在時刻のままにする。
    part_ids : list[str] | None
        一緒に入れるパートの ID。
    """
    async with session_factory() as session:
        file = File(
            id=file_id,
            tenant_id=tenant_id,
            name=f"{file_id}.txt",
            display_name=display_name,
            reference="ref",
            status=int(status),
            user_id=user_id,
            index_id=index_id,
        )
        if updated_at is not None:
            file.updated_at = updated_at
        session.add(file)
        await session.flush()
        for part_id in part_ids or []:
            session.add(FilePart(id=part_id, tenant_id=tenant_id, file_id=file_id))
        await session.commit()


async def get_file(
    session_factory: async_sessionmaker[AsyncSession], file_id: str
) -> File | None:
    """API 呼び出し後の DB の状態を確かめるため、学習ファイルを新しいセッションで取り出す。

    Parameters
    ----------
    session_factory : async_sessionmaker[AsyncSession]
        テスト用 DB のセッションファクトリ。
    file_id : str
        ファイル ID。

    Returns
    -------
    File | None
        見つかったファイル。無ければ None。
    """
    async with session_factory() as session:
        return await session.get(File, file_id)


async def get_part_ids(
    session_factory: async_sessionmaker[AsyncSession], file_id: str
) -> list[str]:
    """ファイルに紐づくパートの ID を、順序に依存せず比較できるよう並べ替えて返す。

    Parameters
    ----------
    session_factory : async_sessionmaker[AsyncSession]
        テスト用 DB のセッションファクトリ。
    file_id : str
        ファイル ID。

    Returns
    -------
    list[str]
        昇順に並べたパート ID。
    """
    async with session_factory() as session:
        result = await session.execute(
            select(FilePart.id).where(FilePart.file_id == file_id)
        )
        return sorted(result.scalars().all())


def write_stream(lines: list[str]) -> Callable[[str], None]:
    """execute 時に Waha! がストリームファイルへ書き込む動きを再現する。

    FakeWahaClient.on_execute_with_stream_file に渡すフックを作る。

    Parameters
    ----------
    lines : list[str]
        ストリームファイルへ書き込む行（改行・空行を含めてそのまま書く）。

    Returns
    -------
    Callable[[str], None]
        ストリームファイルのパスを受け取り、lines を追記する関数。
    """

    def _write(path: str) -> None:
        """ストリームファイルに lines を追記する。

        Parameters
        ----------
        path : str
            ストリームファイルのパス。
        """
        with Path(path).open("a", encoding="utf-8") as f:
            f.write("".join(lines))

    return _write


def event_types(events: list[dict[str, Any]]) -> list[str]:
    """SSE イベントの種類だけを並べ、送られた順序を検証しやすくする。

    Parameters
    ----------
    events : list[dict[str, Any]]
        parse_sse で取り出したイベント。

    Returns
    -------
    list[str]
        各イベントの type。
    """
    return [e["type"] for e in events]


def make_service(
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    waha: FakeWahaClient,
    naw: FakeNawApiClient,
) -> MessageContentStreamService:
    """API を通さずにサービスを直接呼ぶテスト用に、偽クライアントを差し込んだサービスを作る。

    Parameters
    ----------
    settings : Settings
        サービスに使う設定。
    session_factory : async_sessionmaker[AsyncSession]
        テスト用 DB のセッションファクトリ。
    waha : FakeWahaClient
        偽 Waha! クライアント。
    naw : FakeNawApiClient
        偽 NAW API クライアント。

    Returns
    -------
    MessageContentStreamService
        テスト用の依存で作ったサービス。
    """
    return MessageContentStreamService(
        settings=settings,
        session_factory=session_factory,
        waha=waha,  # 偽物を差し込むため型は一致しない
        naw=naw,
    )
