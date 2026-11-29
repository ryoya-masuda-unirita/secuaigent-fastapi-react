import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import LibraryContent
from app.services import library_content_service


async def test_get_library_content(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """保存済みのライブラリ本文を {"data": 本文} で返すこと"""
    async with session_factory() as session:
        await library_content_service.save_generated_library(
            session, "lib-1", "題", "# 本文"
        )
    res = await client.get("/api/libraries/lib-1/content")
    assert res.status_code == 200
    assert res.json() == {"data": "# 本文"}


async def test_get_library_content_not_found(client: httpx.AsyncClient) -> None:
    """存在しないライブラリは 404 と ErrorResponse を返すこと"""
    res = await client.get("/api/libraries/missing/content")
    assert res.status_code == 404
    body = res.json()
    assert body["message"] == "対象データが見つかりません"
    assert isinstance(body["timestamp"], int)


async def test_delete_library_content(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """ライブラリ本文を削除でき、存在しなくても 204 になること"""
    async with session_factory() as session:
        await library_content_service.save_generated_library(
            session, "lib-1", "題", "本文"
        )
    res = await client.delete("/api/libraries/lib-1")
    assert res.status_code == 204
    async with session_factory() as session:
        assert await session.get(LibraryContent, "lib-1") is None
    res = await client.delete("/api/libraries/lib-1")
    assert res.status_code == 204


async def test_save_content_upsert(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """既存のライブラリは上書きし、本文の None は空文字、タイトルの None は None で保存すること"""
    async with session_factory() as session:
        await library_content_service.save_generated_library(
            session, "lib-1", "初版の題", "初版"
        )
        await library_content_service.save_generated_library(
            session, "lib-1", None, None
        )
    async with session_factory() as session:
        entity = await session.get(LibraryContent, "lib-1")
        assert entity is not None
        assert entity.content == ""
        assert entity.title is None


async def _seed(
    session_factory: async_sessionmaker[AsyncSession], rows: dict[str, str | None]
) -> None:
    """ライブラリ ID とタイトルの組を本文付きで保存する。

    Parameters
    ----------
    session_factory : async_sessionmaker[AsyncSession]
        DB セッションの作成元。
    rows : dict[str, str | None]
        ライブラリ ID からタイトルへの対応。
    """
    async with session_factory() as session:
        for library_id, title in rows.items():
            await library_content_service.save_generated_library(
                session, library_id, title, "本文"
            )


async def test_find_library_titles(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """ID のリストでタイトルを返し、ローカルに無い・タイトルが無い ID は返さないこと"""
    await _seed(session_factory, {"lib-1": "議事録", "lib-2": None})
    res = await client.post(
        "/api/libraries/titles", json={"libraryIds": ["lib-1", "lib-2", "missing"]}
    )
    assert res.status_code == 200
    assert res.json() == {"data": [{"libraryId": "lib-1", "title": "議事録"}]}


async def test_find_library_titles_too_many_ids(client: httpx.AsyncClient) -> None:
    """ID が 1,000 件を超えると 400 になること"""
    res = await client.post(
        "/api/libraries/titles",
        json={"libraryIds": [f"lib-{i}" for i in range(1001)]},
    )
    assert res.status_code == 400


async def test_update_library_title(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """ローカルにあるライブラリのタイトルを更新して 204 を返すこと"""
    await _seed(session_factory, {"lib-1": "旧"})
    res = await client.put("/api/libraries/lib-1/title", json={"title": "新"})
    assert res.status_code == 204
    async with session_factory() as session:
        entity = await session.get(LibraryContent, "lib-1")
        assert entity is not None
        assert entity.title == "新"
        assert entity.content == "本文"


async def test_update_library_title_not_found(client: httpx.AsyncClient) -> None:
    """ローカルに無いライブラリのタイトル更新は 404 になること"""
    res = await client.put("/api/libraries/missing/title", json={"title": "新"})
    assert res.status_code == 404


async def test_update_library_title_invalid(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """空白だけ・256 文字以上のタイトルは 400 になり、255 文字は保存できること"""
    await _seed(session_factory, {"lib-1": "旧"})
    blank = await client.put("/api/libraries/lib-1/title", json={"title": "  "})
    too_long = await client.put(
        "/api/libraries/lib-1/title", json={"title": "あ" * 256}
    )
    max_len = await client.put("/api/libraries/lib-1/title", json={"title": "あ" * 255})
    assert blank.status_code == 400
    assert too_long.status_code == 400
    assert max_len.status_code == 204


async def test_search_library_titles(
    client: httpx.AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """検索語に大文字小文字を区別せず部分一致する ID を返し、%・_ は文字として扱うこと"""
    await _seed(
        session_factory,
        {
            "lib-1": "Weekly Report",
            "lib-2": "100% 達成",
            "lib-3": "100 達成",
            "lib-4": "a_b",
            "lib-5": "axb",
            "lib-6": None,
        },
    )
    weekly = await client.post(
        "/api/libraries/titles/search", json={"keyword": "REPORT"}
    )
    percent = await client.post("/api/libraries/titles/search", json={"keyword": "0%"})
    underscore = await client.post(
        "/api/libraries/titles/search", json={"keyword": "a_"}
    )
    assert weekly.json() == {"data": ["lib-1"]}
    assert percent.json() == {"data": ["lib-2"]}
    assert underscore.json() == {"data": ["lib-4"]}


async def test_search_library_titles_blank_keyword(client: httpx.AsyncClient) -> None:
    """空白だけの検索語は 400 になること"""
    res = await client.post("/api/libraries/titles/search", json={"keyword": " "})
    assert res.status_code == 400
