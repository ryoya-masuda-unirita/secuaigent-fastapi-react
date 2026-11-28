from datetime import UTC, datetime, timedelta, timezone

from app.schemas.prompt_template import PromptTemplateResponse

JST = timezone(timedelta(hours=9))


def _response(
    updated_at: datetime, added_at: datetime | None = None
) -> PromptTemplateResponse:
    """テスト用の PromptTemplateResponse を作る。

    Parameters
    ----------
    updated_at : datetime
        更新日時。
    added_at : datetime | None
        紐付け日時。

    Returns
    -------
    PromptTemplateResponse
        作成したレスポンス。
    """
    return PromptTemplateResponse(
        id="t1",
        tenantId="tenant",
        name="n",
        description=None,
        systemPrompt="p",
        groups=set(),
        updatedAt=updated_at,
        addedAt=added_at,
    )


class TestPromptTemplateResponseTimezone:
    """PromptTemplateResponse の日時のタイムゾーン（NAW-1480）"""

    def test_naive_datetime_is_returned_as_utc(self) -> None:
        """タイムゾーンの無い日時は UTC として、時刻を変えずにタイムゾーン付きで返ること"""
        body = _response(
            datetime(2026, 11, 27, 1, 0, 0), datetime(2026, 11, 27, 2, 0, 0)
        )

        dumped = body.model_dump(mode="json")

        assert dumped["updatedAt"] == "2026-11-27T01:00:00Z"
        assert dumped["addedAt"] == "2026-11-27T02:00:00Z"

    def test_aware_datetime_keeps_instant(self) -> None:
        """タイムゾーン付きの日時は、指す時刻を変えずに返ること"""
        jst = datetime(2026, 11, 27, 10, 0, 0, tzinfo=JST)

        body = _response(jst)

        assert body.updatedAt == datetime(2026, 11, 27, 1, 0, 0, tzinfo=UTC)
        assert body.updatedAt.utcoffset() == timedelta(hours=9)

    def test_added_at_none_stays_none(self) -> None:
        """addedAt が None のときは None のまま返ること"""
        body = _response(datetime(2026, 11, 27, 1, 0, 0))

        assert body.addedAt is None
