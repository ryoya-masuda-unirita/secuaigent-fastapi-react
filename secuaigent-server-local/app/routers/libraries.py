from fastapi import APIRouter, Response, status

from app.core.deps import SessionDep
from app.schemas.library import (
    FindLibraryTitlesRequest,
    LibraryTitleResponse,
    SearchLibraryTitlesRequest,
    UpdateLibraryTitleRequest,
)
from app.services import library_content_service

router = APIRouter(prefix="/api/libraries", tags=["libraries"])


@router.get("/{library_id}/content")
async def get_library_content(library_id: str, session: SessionDep) -> dict[str, str]:
    """回答と一緒に生成したライブラリの本文を返す。

    Parameters
    ----------
    library_id : str
        NAW 本体のライブラリ ID。
    session : AsyncSession
        DB セッション。

    Returns
    -------
    dict[str, str]
        ``{"data": 本文}``。

    Raises
    ------
    EntityNotFoundError
        ライブラリの本文が保存されていない場合（404）。
    """
    return {"data": await library_content_service.get_content(session, library_id)}


@router.post("/titles")
async def find_library_titles(
    request: FindLibraryTitlesRequest, session: SessionDep
) -> dict[str, list[LibraryTitleResponse]]:
    """ID のリストで、ローカルにあるライブラリのタイトルを返す（NAW-1471）。

    Parameters
    ----------
    request : FindLibraryTitlesRequest
        問い合わせるライブラリ ID のリスト。
    session : AsyncSession
        DB セッション。

    Returns
    -------
    dict[str, list[LibraryTitleResponse]]
        ``{"data": [{"libraryId", "title"}, ...]}``。タイトルが無い ID は含めない。
    """
    titles = await library_content_service.find_titles(session, request.libraryIds)
    return {
        "data": [
            LibraryTitleResponse(libraryId=library_id, title=title)
            for library_id, title in titles
        ]
    }


@router.post("/titles/search")
async def search_library_titles(
    request: SearchLibraryTitlesRequest, session: SessionDep
) -> dict[str, list[str]]:
    """タイトルに検索語が部分一致するライブラリ ID を返す（NAW-1471）。

    Parameters
    ----------
    request : SearchLibraryTitlesRequest
        検索語。
    session : AsyncSession
        DB セッション。

    Returns
    -------
    dict[str, list[str]]
        ``{"data": [ライブラリ ID, ...]}``。
    """
    return {
        "data": await library_content_service.search_library_ids(
            session, request.keyword
        )
    }


@router.put("/{library_id}/title", status_code=status.HTTP_204_NO_CONTENT)
async def update_library_title(
    library_id: str, request: UpdateLibraryTitleRequest, session: SessionDep
) -> Response:
    """ローカルにあるライブラリのタイトルを更新する（NAW-1471）。

    Parameters
    ----------
    library_id : str
        NAW 本体のライブラリ ID。
    request : UpdateLibraryTitleRequest
        新しいタイトル。
    session : AsyncSession
        DB セッション。

    Returns
    -------
    Response
        本文なしの 204 応答。

    Raises
    ------
    EntityNotFoundError
        ローカルにそのライブラリが無い場合（404）。
    """
    await library_content_service.update_title(session, library_id, request.title)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{library_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_library_content(library_id: str, session: SessionDep) -> Response:
    """ライブラリの本文を削除する。

    移植元と同じく、存在しない ID でもエラーにせず 204 を返す。

    Parameters
    ----------
    library_id : str
        NAW 本体のライブラリ ID。
    session : AsyncSession
        DB セッション。

    Returns
    -------
    Response
        本文なしの 204 応答。
    """
    await library_content_service.delete_content(session, library_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
