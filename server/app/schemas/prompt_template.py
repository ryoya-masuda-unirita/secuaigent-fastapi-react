from datetime import UTC, datetime

from pydantic import BaseModel, Field, field_validator

from app.models.prompt_template import NAME_MAX_LENGTH


class PromptTemplateCreateRequest(BaseModel):
    """作成・更新で共用するリクエスト。

    移植元は検証がなく、DBカラム長（32文字）を超える名前は保存時に500になる。
    保存前に400で返すため、テンプレート名にDBカラムと同じ上限を設定する（Issue #171）。
    """

    name: str = Field(max_length=NAME_MAX_LENGTH)
    description: str | None = None
    systemPrompt: str
    groups: set[str] | None = None


class PromptTemplateCreateResponse(BaseModel):
    """作成・更新のレスポンス。移植元同様、groupsにはグループIDを返す。"""

    id: str
    tenantId: str
    name: str
    description: str | None
    systemPrompt: str
    groups: set[str]


class PromptTemplateResponse(BaseModel):
    """一覧取得のレスポンス。移植元同様、groupsにはグループ名を返す。

    addedAtは、グループ所属テンプレート一覧（中間テーブル起点）取得時のみ設定される
    紐付け日時。それ以外の一覧取得では常にNone。
    """

    id: str
    tenantId: str
    name: str
    description: str | None
    systemPrompt: str
    groups: set[str]
    updatedAt: datetime
    addedAt: datetime | None = None

    @field_validator("updatedAt", "addedAt")
    @classmethod
    def _ensure_utc(cls, value: datetime | None) -> datetime | None:
        """タイムゾーンの無い日時を UTC として扱う。

        タイムゾーンの無い日時で返すと、画面が UTC の時刻を日本時間として表示し
        9 時間ずれる（NAW-1480）。DB には UTC で保存されるため、ドライバによって
        タイムゾーンが落ちた値（SQLite など）にも UTC を付け、必ずタイムゾーン付きで返す。

        Parameters
        ----------
        value : datetime | None
            DB から取得した日時。

        Returns
        -------
        datetime | None
            タイムゾーン付きの日時。None はそのまま返す。
        """
        if value is None or value.tzinfo is not None:
            return value
        return value.replace(tzinfo=UTC)


class PagedPromptTemplateResponse(BaseModel):
    """プロンプトテンプレート一覧のページングレスポンス。"""

    content: list[PromptTemplateResponse]
    totalElements: int
    number: int
    size: int
