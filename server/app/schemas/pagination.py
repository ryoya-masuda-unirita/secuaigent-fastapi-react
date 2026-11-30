"""一覧 API のページ応答の共通スキーマ（移植元は Spring の `Page<T>`）。

各一覧のページ応答は、ここの汎用型を具体化したものを継承した名前付きクラスにする。
汎用型をそのまま応答の型に使うと OpenAPI の型名が `PagedResponse_XXX_` になり、
応答の定義が変わってしまうため。継承したクラスの名前・docstring がそのまま
OpenAPI の型名・説明になる。
"""

from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class PagedResponse(BaseModel, Generic[T]):
    """ページ応答の共通の項目（内容・総件数・ページ番号・ページの大きさ）。

    Attributes
    ----------
    content : list[T]
        このページの要素。
    totalElements : int
        全ページを合わせた件数。
    number : int
        ページ番号（0 始まり）。
    size : int
        1 ページの件数。
    """

    content: list[T]
    totalElements: int
    number: int
    size: int


class PagedResponseWithPageCount(PagedResponse[T], Generic[T]):
    """共通の項目に、総ページ数とこのページの件数を加えたページ応答。

    Attributes
    ----------
    totalPages : int
        総ページ数。
    numberOfElements : int
        このページの要素の件数。
    """

    totalPages: int
    numberOfElements: int
