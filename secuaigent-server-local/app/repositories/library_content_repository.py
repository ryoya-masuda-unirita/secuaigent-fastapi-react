from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col

from app.models import LibraryContent


async def find_by_id(session: AsyncSession, library_id: str) -> LibraryContent | None:
    """ライブラリ ID でライブラリ本文を取得する。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    library_id : str
        ライブラリ ID。

    Returns
    -------
    LibraryContent | None
        見つかったライブラリ本文。なければ None。
    """
    return await session.get(LibraryContent, library_id)


async def delete_by_id(session: AsyncSession, library_id: str) -> None:
    """ライブラリ ID でライブラリ本文を削除する。

    Spring Data 3 の deleteById と同じく、存在しなくても例外にせず何もしない。
    コミットは呼び出し側で行う。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    library_id : str
        ライブラリ ID。
    """
    # Spring Data 3 の deleteById と同じく、存在しなくても何もしない
    await session.execute(
        delete(LibraryContent).where(LibraryContent.library_id == library_id)
    )


async def find_by_ids(
    session: AsyncSession, library_ids: list[str]
) -> list[LibraryContent]:
    """ライブラリ ID のリストでライブラリ本文をまとめて取得する。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    library_ids : list[str]
        ライブラリ ID のリスト。

    Returns
    -------
    list[LibraryContent]
        見つかったライブラリ本文（ライブラリ ID 昇順）。無い ID は含まない。
    """
    if not library_ids:
        return []
    result = await session.execute(
        select(LibraryContent)
        .where(col(LibraryContent.library_id).in_(library_ids))
        .order_by(col(LibraryContent.library_id))
    )
    return list(result.scalars().all())


async def find_library_ids_by_title_containing(
    session: AsyncSession, keyword: str
) -> list[str]:
    """タイトルに検索語が大文字・小文字を区別せずに部分一致するライブラリ ID を返す。

    ``%``・``_`` も文字として扱う（移植元 ``findLibraryIdsByTitleContaining``）。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    keyword : str
        検索語。

    Returns
    -------
    list[str]
        一致したライブラリ ID（昇順）。
    """
    escaped = (
        keyword.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    )
    title = col(LibraryContent.title)
    result = await session.execute(
        select(LibraryContent.library_id)
        .where(func.lower(title).like(f"%{escaped}%", escape="\\"))
        .order_by(col(LibraryContent.library_id))
    )
    return list(result.scalars().all())
