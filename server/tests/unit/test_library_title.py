import pytest

from app.core.library_title import (
    LOCAL_TITLE_MARKER,
    TitleCheck,
    check_generated_title,
    check_rename,
    is_stored_locally,
)


def test_is_stored_locally() -> None:
    """目印のタイトルだけをローカルにあるとみなすこと"""
    assert is_stored_locally(LOCAL_TITLE_MARKER)
    assert not is_stored_locally("議事録")
    assert not is_stored_locally(None)


@pytest.mark.parametrize(
    ("must_be_local", "new_title", "expected"),
    [
        (True, LOCAL_TITLE_MARKER, TitleCheck.OK),
        (True, "議事録", TitleCheck.MARKER_REQUIRED),
        (False, "議事録", TitleCheck.OK),
        (False, LOCAL_TITLE_MARKER, TitleCheck.MARKER_NOT_ALLOWED),
    ],
)
def test_check_generated_title(
    must_be_local: bool, new_title: str, expected: TitleCheck
) -> None:
    """生成したタイトルは、ローカルに置くべきかどうかと目印かどうかが合うときだけ OK になること"""
    assert check_generated_title(must_be_local, new_title) == expected


@pytest.mark.parametrize(
    ("current_title", "must_be_local", "new_title", "expected"),
    [
        (LOCAL_TITLE_MARKER, False, LOCAL_TITLE_MARKER, TitleCheck.OK),
        (LOCAL_TITLE_MARKER, False, "議事録", TitleCheck.MARKER_REQUIRED),
        ("旧", True, "新", TitleCheck.OK),
        ("旧", True, LOCAL_TITLE_MARKER, TitleCheck.MARKER_NOT_ALLOWED),
        (None, True, "議事録", TitleCheck.MARKER_REQUIRED),
        (None, True, LOCAL_TITLE_MARKER, TitleCheck.OK),
        (None, False, "議事録", TitleCheck.OK),
        (None, False, LOCAL_TITLE_MARKER, TitleCheck.MARKER_NOT_ALLOWED),
    ],
)
def test_check_rename(
    current_title: str | None, must_be_local: bool, new_title: str, expected: TitleCheck
) -> None:
    """名前の変更では今のタイトルで置き場所を決め、タイトルが無いときだけアシスタントで決めること"""
    assert check_rename(current_title, must_be_local, new_title) == expected
