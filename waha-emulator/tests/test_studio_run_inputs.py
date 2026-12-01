import base64

import pytest

from waha_emulator.workflows.service import (
    RUN_ATTACHMENT_MAX_BYTES,
    StudioRunError,
    parse_run_attachment,
    parse_run_history,
    parse_run_inputs,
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


def test_parse_run_inputs_reads_chat_fields() -> None:
    """チャットの質問・添付・会話履歴を読み、ほかは空にすること"""
    inputs = parse_run_inputs(
        {
            "question": "旅費は？",
            "attachment": {"data": base64.b64encode(b"x").decode()},
            "history": [{"role": "USER", "content": "前"}],
        }
    )

    assert inputs.question == "旅費は？"
    assert inputs.attachment is not None
    assert inputs.history is not None
    assert inputs.file is None
    assert inputs.params == {}
    assert inputs.suffix is None


def test_parse_run_inputs_reads_learning_fields() -> None:
    """学習のファイル・splitLength・filepath を、server-local と同じスロット・パラメータにすること"""
    inputs = parse_run_inputs(
        {
            "file": {
                "filename": "keihi.md",
                "contentType": "text/markdown",
                "data": base64.b64encode("精算".encode()).decode(),
            },
            "splitLength": " 500 ",
            "filepath": "/mnt/file-server",
        }
    )

    assert inputs.file is not None
    assert inputs.file.filename == "keihi.md"
    assert inputs.file.data == "精算".encode()
    assert inputs.params == {"splitLength": "500", "filepath": "/mnt/file-server"}


def test_parse_run_inputs_reads_sync_fields_and_suffix() -> None:
    """同期の start・end と、接尾辞を読むこと（空の値は省いたものとして扱う）"""
    inputs = parse_run_inputs(
        {"start": "0", "end": "100", "suffix": "hr", "filepath": " "}
    )

    assert inputs.params == {"start": "0", "end": "100"}
    assert inputs.suffix == "hr"


def test_parse_run_inputs_builds_part_ids_file() -> None:
    """削除のパート ID を、1 行に 1 つの file スロットにすること（空の要素は落とす）"""
    inputs = parse_run_inputs({"partIds": ["11", " 12 ", ""]})

    assert inputs.file is not None
    assert inputs.file.data.decode().splitlines() == ["11", "12"]


@pytest.mark.parametrize("value", [None, [], [""]])
def test_parse_run_inputs_empty_part_ids_are_absent(value: object) -> None:
    """省略・空のパート ID は、file スロットなしにすること"""
    assert parse_run_inputs({"partIds": value}).file is None


@pytest.mark.parametrize(
    "body",
    [
        [1],
        {"question": 1},
        {"partIds": "11"},
        {"partIds": [1]},
        {"partIds": ["x" * 201]},
        {"start": 0},
        {"suffix": "x" * 1001},
        {
            "file": {"data": base64.b64encode(b"x").decode()},
            "partIds": ["1"],
        },
    ],
)
def test_parse_run_inputs_rejects_invalid_body(body: object) -> None:
    """形の違う本文は、400 にすること"""
    with pytest.raises(StudioRunError) as error:
        parse_run_inputs(body)

    assert error.value.status == 400
