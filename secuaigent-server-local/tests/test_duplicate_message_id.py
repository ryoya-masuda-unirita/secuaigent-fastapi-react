"""登録済みの messageId で新しい質問を送ったときの 409（#637）のテスト。

移植元は重複を扱わず、一意制約違反の 500 になる。ここでは Waha! を呼ぶ前に 409 で返し、
同時送信で登録時に制約違反になった場合も 409 にする。
"""

import logging
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.errors import ResponseStatusError
from app.models import MessageContent, MessageContentFile, MessageContentStatus
from app.repositories import message_content_repository
from app.schemas.message import CreateMessageContentCommand
from app.services import message_content_service
from app.services.message_content_stream_service import MessageContentStreamService
from tests.conftest import FakeNawApiClient, FakeWahaClient
from tests.helpers import insert_message_content, multipart_files

CONTENT_URL = "/api/messages/content"
LEGACY_URL = "/api/messages/content/stream"
SYNC_URL = "/api/messages/content/sync"
EXISTING_CONTENT_ID = "c" * 32
MESSAGE_ID = "msg-1"
TEXT_DATA = {"assistantId": "svc", "messageId": MESSAGE_ID, "userInput": "質問"}
ATTACHMENT: tuple[str, bytes, str] = ("a.txt", b"hello", "text/plain")


async def count_rows(
    session_factory: async_sessionmaker[AsyncSession], model: type
) -> int:
    """テーブルの件数を数える。

    Parameters
    ----------
    session_factory : async_sessionmaker[AsyncSession]
        テスト用 DB のセッションファクトリ。
    model : type
        数えるテーブルのモデル。

    Returns
    -------
    int
        件数。
    """
    async with session_factory() as session:
        result = await session.execute(select(func.count()).select_from(model))
        return int(result.scalar_one())


@pytest.fixture
async def existing_content(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """``MESSAGE_ID`` のメッセージ内容を登録済みにする。

    Parameters
    ----------
    session_factory : async_sessionmaker[AsyncSession]
        テスト用 DB のセッションファクトリ。
    """
    await insert_message_content(
        session_factory, content_id=EXISTING_CONTENT_ID, message_id=MESSAGE_ID
    )


def patch_exists_by_message_id(
    monkeypatch: pytest.MonkeyPatch, answers: list[bool]
) -> None:
    """``exists_by_message_id`` の結果を、渡した順に返すよう差し替える。

    事前の確認を通ったあとに別のリクエストが登録した状態（同時送信）を再現するため。
    一覧を使い切ったあとは、本物の処理で確かめる。

    Parameters
    ----------
    monkeypatch : pytest.MonkeyPatch
        差し替えに使う pytest の fixture。
    answers : list[bool]
        先頭から順に返す結果。
    """
    original: Callable[[AsyncSession, str], Awaitable[bool]] = (
        message_content_repository.exists_by_message_id
    )

    async def _fake(session: AsyncSession, message_id: str) -> bool:
        """用意した結果を順に返し、使い切ったら本物を呼ぶ。

        Parameters
        ----------
        session : AsyncSession
            DB セッション。
        message_id : str
            メッセージ ID。

        Returns
        -------
        bool
            登録済みとみなすなら True。
        """
        if answers:
            return answers.pop(0)
        return await original(session, message_id)

    monkeypatch.setattr(message_content_repository, "exists_by_message_id", _fake)


@pytest.mark.usefixtures("existing_content")
async def test_content_duplicate_message_id_returns_409(
    client: httpx.AsyncClient,
    fake_waha: FakeWahaClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """登録済みの messageId を SSE の生成 API に送ると、Waha! を呼ばずに 409 を返すこと"""
    res = await client.post(
        CONTENT_URL, files=multipart_files(TEXT_DATA, attachments=[ATTACHMENT])
    )

    assert res.status_code == HTTPStatus.CONFLICT
    body = res.json()
    assert list(body) == ["timestamp", "status", "error", "path"]
    assert body["status"] == HTTPStatus.CONFLICT
    assert body["error"] == "Conflict"
    assert body["path"] == CONTENT_URL
    assert fake_waha.calls == []
    assert await count_rows(session_factory, MessageContent) == 1
    assert await count_rows(session_factory, MessageContentFile) == 0
    async with session_factory() as session:
        existing = await session.get(MessageContent, EXISTING_CONTENT_ID)
        assert existing is not None
        assert existing.answer == "既存の回答"


@pytest.mark.usefixtures("existing_content")
async def test_legacy_stream_duplicate_message_id_returns_409(
    client: httpx.AsyncClient,
    fake_waha: FakeWahaClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """旧形式のストリーム API でも、登録済みの messageId は 409 になること"""
    res = await client.post(LEGACY_URL, files=multipart_files(TEXT_DATA))

    assert res.status_code == HTTPStatus.CONFLICT
    assert fake_waha.calls == []
    assert await count_rows(session_factory, MessageContent) == 1


@pytest.mark.usefixtures("existing_content")
async def test_sync_duplicate_message_id_returns_409(
    client: httpx.AsyncClient,
    fake_waha: FakeWahaClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """旧形式の同期 API では、Waha! のジョブを実行する前に 409 を返すこと"""
    res = await client.post(SYNC_URL, files=multipart_files(TEXT_DATA))

    assert res.status_code == HTTPStatus.CONFLICT
    assert res.json()["error"] == "Conflict"
    assert fake_waha.calls == []
    assert await count_rows(session_factory, MessageContent) == 1


@pytest.mark.usefixtures("existing_content")
async def test_duplicate_message_id_logs_warning_without_stack(
    client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    """重複時はメッセージ ID を含む警告を 1 行だけ出し、例外のスタックを出さないこと"""
    with caplog.at_level(logging.DEBUG):
        res = await client.post(CONTENT_URL, files=multipart_files(TEXT_DATA))

    assert res.status_code == HTTPStatus.CONFLICT
    warnings = [
        r
        for r in caplog.records
        if r.levelno == logging.WARNING and MESSAGE_ID in r.getMessage()
    ]
    assert len(warnings) == 1
    assert all(r.exc_info is None for r in caplog.records)
    assert all(r.levelno < logging.ERROR for r in caplog.records)


@pytest.mark.usefixtures("existing_content")
async def test_sync_race_on_insert_returns_409(
    client: httpx.AsyncClient,
    fake_waha: FakeWahaClient,
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """同期 API で、確認後に別のリクエストが先に登録していた場合も 409 になること"""
    patch_exists_by_message_id(monkeypatch, [False])

    res = await client.post(SYNC_URL, files=multipart_files(TEXT_DATA))

    assert res.status_code == HTTPStatus.CONFLICT
    assert fake_waha.call_names()[0] == "start_session"
    assert await count_rows(session_factory, MessageContent) == 1


@pytest.mark.usefixtures("existing_content")
async def test_prepare_stream_race_returns_409(
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    fake_waha: FakeWahaClient,
    fake_naw: FakeNawApiClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ストリームの準備で登録時に一意制約違反になっても、409 にして仮のレコードとファイルを残さないこと"""
    patch_exists_by_message_id(monkeypatch, [False])
    service = MessageContentStreamService(
        settings=settings,
        session_factory=session_factory,
        waha=fake_waha,  # 偽物を差し込むため型は一致しない
        naw=fake_naw,
    )
    command = CreateMessageContentCommand(
        assistant_id="svc",
        message_id=MESSAGE_ID,
        message_content_id=None,
        additional_prompt=None,
        user_input="質問",
    )

    async with session_factory() as session:
        with pytest.raises(ResponseStatusError) as exc_info:
            await service.prepare_stream(session, command)

    assert exc_info.value.status_code == HTTPStatus.CONFLICT
    assert exc_info.value.__cause__ is None
    assert await count_rows(session_factory, MessageContent) == 1
    stream_dir = Path(settings.stream_output_dir)
    assert not stream_dir.exists() or list(stream_dir.iterdir()) == []


@pytest.mark.usefixtures("existing_content")
async def test_add_new_message_content_reraises_other_integrity_error(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """メッセージ ID の重複でない制約違反（主キーの重複）は、409 にせずそのまま伝えること"""
    duplicate_id = MessageContent(
        id=EXISTING_CONTENT_ID,
        message_id="msg-2",
        status=MessageContentStatus.OK.value,
        question="質問",
        answer="",
    )

    async with session_factory() as session:
        with pytest.raises(IntegrityError):
            await message_content_service.add_new_message_content(session, duplicate_id)
