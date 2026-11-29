from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import EntityNotFoundError
from app.models import LibraryContent
from app.repositories import library_content_repository


async def get_content(session: AsyncSession, library_id: str) -> str:
    """生成済みライブラリの本文を取得する。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    library_id : str
        ライブラリ ID。

    Returns
    -------
    str
        ライブラリ本文。

    Raises
    ------
    EntityNotFoundError
        ライブラリ本文が登録されていない場合。
    """
    entity = await library_content_repository.find_by_id(session, library_id)
    if entity is None:
        raise EntityNotFoundError("対象データが見つかりません")
    return entity.content


async def save_generated_library(
    session: AsyncSession, library_id: str, title: str | None, content: str | None
) -> None:
    """生成したライブラリのタイトルと本文を保存し、既にあれば上書きする。

    タイトルは NAW には送らず、ここにだけ持つ（NAW-1471）。本文が None の場合は
    空文字列として保存する（列は NOT NULL のため）。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    library_id : str
        ライブラリ ID。
    title : str | None
        生成したタイトル。空なら None。
    content : str | None
        保存する本文。
    """
    entity = await library_content_repository.find_by_id(session, library_id)
    if entity is None:
        entity = LibraryContent(
            library_id=library_id, title=title, content=content or ""
        )
        session.add(entity)
    else:
        entity.title = title
        entity.content = content or ""
        entity.touch()
    await session.commit()


async def find_titles(
    session: AsyncSession, library_ids: list[str]
) -> list[tuple[str, str]]:
    """ID のうち、ローカルにタイトルがあるライブラリのタイトルを返す。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    library_ids : list[str]
        ライブラリ ID のリスト。

    Returns
    -------
    list[tuple[str, str]]
        ``(ライブラリ ID, タイトル)`` のリスト。ローカルに無い・タイトルが無い
        ライブラリは含めない。
    """
    entities = await library_content_repository.find_by_ids(session, library_ids)
    return [
        (entity.library_id, entity.title)
        for entity in entities
        if entity.title is not None
    ]


async def update_title(session: AsyncSession, library_id: str, title: str) -> None:
    """ライブラリのタイトルを更新してコミットする。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    library_id : str
        ライブラリ ID。
    title : str
        新しいタイトル。

    Raises
    ------
    EntityNotFoundError
        ローカルにそのライブラリが無い場合。
    """
    entity = await library_content_repository.find_by_id(session, library_id)
    if entity is None:
        raise EntityNotFoundError("対象データが見つかりません")
    entity.title = title
    entity.touch()
    await session.commit()


async def search_library_ids(session: AsyncSession, keyword: str) -> list[str]:
    """タイトルに検索語が部分一致するライブラリ ID を返す。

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
    return await library_content_repository.find_library_ids_by_title_containing(
        session, keyword
    )


async def delete_content(session: AsyncSession, library_id: str) -> None:
    """ライブラリ本文を削除してコミットする。

    存在しない ID を指定してもエラーにしない（移植元 deleteById と同じ）。

    Parameters
    ----------
    session : AsyncSession
        DB セッション。
    library_id : str
        ライブラリ ID。
    """
    await library_content_repository.delete_by_id(session, library_id)
    await session.commit()
