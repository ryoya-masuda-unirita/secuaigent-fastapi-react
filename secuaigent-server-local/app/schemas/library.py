from pydantic import BaseModel, ConfigDict, Field, field_validator

# 画面の 1 ページ分（最大 100 件）を問い合わせる想定で、件数に上限を置く（移植元と同じ）
FIND_TITLES_MAX_IDS = 1000
# NAW のライブラリ名の長さに合わせる
TITLE_MAX_LENGTH = 255


def _require_not_blank(value: str) -> str:
    """空白だけの文字列を弾く（移植元 ``@NotBlank`` 相当）。

    Parameters
    ----------
    value : str
        検証する文字列。

    Returns
    -------
    str
        検証済みの文字列。

    Raises
    ------
    ValueError
        空白だけの場合。
    """
    if not value.strip():
        raise ValueError("must not be blank")
    return value


class FindLibraryTitlesRequest(BaseModel):
    """移植元 FindLibraryTitlesRequest（POST /api/libraries/titles の本文）。"""

    model_config = ConfigDict(extra="ignore")

    libraryIds: list[str] = Field(max_length=FIND_TITLES_MAX_IDS)


class SearchLibraryTitlesRequest(BaseModel):
    """移植元 SearchLibraryTitlesRequest（POST /api/libraries/titles/search の本文）。"""

    model_config = ConfigDict(extra="ignore")

    keyword: str

    @field_validator("keyword")
    @classmethod
    def _validate_keyword(cls, value: str) -> str:
        """検索語が空白だけでないことを確かめる。

        Parameters
        ----------
        value : str
            検索語。

        Returns
        -------
        str
            検証済みの検索語。
        """
        return _require_not_blank(value)


class UpdateLibraryTitleRequest(BaseModel):
    """移植元 UpdateLibraryTitleRequest（PUT /api/libraries/{id}/title の本文）。"""

    model_config = ConfigDict(extra="ignore")

    title: str = Field(max_length=TITLE_MAX_LENGTH)

    @field_validator("title")
    @classmethod
    def _validate_title(cls, value: str) -> str:
        """タイトルが空白だけでないことを確かめる。

        Parameters
        ----------
        value : str
            タイトル。

        Returns
        -------
        str
            検証済みのタイトル。
        """
        return _require_not_blank(value)


class LibraryTitleResponse(BaseModel):
    """移植元 ``LibraryContentService.LibraryTitle``（ライブラリ ID とタイトル）。"""

    libraryId: str
    title: str
