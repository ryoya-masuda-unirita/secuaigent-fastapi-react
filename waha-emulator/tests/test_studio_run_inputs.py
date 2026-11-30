import base64

import pytest

from waha_emulator.studio.service import (
    RUN_ATTACHMENT_MAX_BYTES,
    StudioRunError,
    parse_run_attachment,
    parse_run_history,
)


def test_parse_run_attachment_keeps_name_type_and_bytes() -> None:
    """添付ファイルの名前・種類・中身を、そのままスロットにすること"""
    data = bytes(range(256))

    slot = parse_run_attachment(
        {
            "filename": "a.png",
            "contentType": "image/png",
            "data": base64.b64encode(data).decode(),
        }
    )

    assert slot is not None
    assert (slot.filename, slot.content_type, slot.data) == ("a.png", "image/png", data)


def test_parse_run_attachment_fills_missing_name_and_type() -> None:
    """名前・種類がなければ、server-local と同じ既定（attachment・octet-stream）にすること"""
    slot = parse_run_attachment({"data": base64.b64encode(b"x").decode()})

    assert slot is not None
    assert (slot.filename, slot.content_type) == (
        "attachment",
        "application/octet-stream",
    )


def test_parse_run_attachment_accepts_exactly_the_limit() -> None:
    """上限ちょうどの大きさは受け付けること"""
    data = b"\0" * RUN_ATTACHMENT_MAX_BYTES

    slot = parse_run_attachment({"data": base64.b64encode(data).decode()})

    assert slot is not None
    assert len(slot.data) == RUN_ATTACHMENT_MAX_BYTES


def test_parse_run_attachment_rejects_over_the_limit() -> None:
    """上限を 1 バイトでも超えると 400 にすること"""
    data = b"\0" * (RUN_ATTACHMENT_MAX_BYTES + 1)

    with pytest.raises(StudioRunError) as error:
        parse_run_attachment({"data": base64.b64encode(data).decode()})

    assert error.value.status == 400


def test_parse_run_attachment_none_is_absent() -> None:
    """省略は、添付なしにすること"""
    assert parse_run_attachment(None) is None


def test_parse_run_history_builds_server_local_json() -> None:
    """会話履歴を、server-local の histories.json と同じ形にすること"""
    slot = parse_run_history(
        [
            {"role": "USER", "content": "こんにちは", "extra": "落とす"},
            {"role": "ASSISTANT", "content": "ご用件は？"},
        ]
    )

    assert slot is not None
    assert slot.filename == "histories.json"
    assert slot.data.decode() == (
        '[{"role":"USER","content":"こんにちは"},'
        '{"role":"ASSISTANT","content":"ご用件は？"}]'
    )


@pytest.mark.parametrize("value", [None, []])
def test_parse_run_history_empty_is_absent(value: object) -> None:
    """省略・空の会話履歴は、送らないこと（server-local も 0 件なら送らない）"""
    assert parse_run_history(value) is None
