"""開始ノード（`start`）。ワークフローに 1 つだけ置く。

server-local から来たもの（チャットなら質問・添付ファイル・会話履歴・textData、
学習・削除・同期なら file スロットとパラメータ）を受け取り、チャットでは質問を次に渡す。
添付・会話履歴は生成AI のチェックで、textData は生成AI・検索にいつも、file スロットと
パラメータは埋め込みが使う。
"""

from typing import Any

from waha_emulator.servicerun.sessions import (
    SLOT_ATTACHMENT,
    SLOT_FILE,
    SLOT_HISTORY,
    SLOT_QUESTION,
    SLOT_TEXTDATA,
)
from waha_emulator.workflows.context import (
    NONE_TEXT,
    NodeContext,
    NodeOutput,
    NodeResult,
    NodeSpec,
    PortSpec,
    WorkflowError,
    WorkflowRequest,
    decode_slot,
    item,
)

TYPE = "start"
CONFIG_KEYS: frozenset[str] = frozenset()
UNKNOWN_TYPE_TEXT = "種類不明"
QUESTION_MISSING_MESSAGE = (
    "question がありません（チャットのワークフローは、質問を受け取って動きます）"
)


def parse_config(raw: dict[str, Any], where: str) -> dict[str, Any]:
    """開始ノードの設定（項目はない）。

    Parameters
    ----------
    raw : dict[str, Any]
        JSON の `config`（未知の項目は flow.py が弾く）。
    where : str
        エラーメッセージに出す場所。

    Returns
    -------
    dict[str, Any]
        空の設定。
    """
    return {}


def read_question(request: WorkflowRequest) -> str:
    """入力から質問を取り出す（チャットのワークフローだけが呼ぶ）。

    Parameters
    ----------
    request : WorkflowRequest
        入力。

    Returns
    -------
    str
        質問。

    Raises
    ------
    WorkflowError
        質問がない・UTF-8 でないとき。
    """
    question = request.inputs.get(SLOT_QUESTION)
    if question is None:
        raise WorkflowError(QUESTION_MISSING_MESSAGE)
    return decode_slot(question, SLOT_QUESTION)


def _file_text(request: WorkflowRequest, slot_name: str) -> str:
    """試し実行で見せる、ファイルのスロットの説明（名前・種類・大きさ）。

    Parameters
    ----------
    request : WorkflowRequest
        入力。
    slot_name : str
        スロット名。

    Returns
    -------
    str
        ファイル名・種類・大きさ。なければ「なし」。
    """
    slot = request.inputs.get(slot_name)
    if slot is None:
        return NONE_TEXT
    return (
        f"{slot.filename}（{slot.content_type or UNKNOWN_TYPE_TEXT}、"
        f"{len(slot.data)} バイト）"
    )


def _slot_text(request: WorkflowRequest, slot_name: str) -> str:
    """試し実行で見せる、文字のスロット（会話履歴・textData）の中身。

    Parameters
    ----------
    request : WorkflowRequest
        入力。
    slot_name : str
        スロット名。

    Returns
    -------
    str
        中身（UTF-8 でなければ大きさ）。なければ「なし」。
    """
    slot = request.inputs.get(slot_name)
    if slot is None:
        return NONE_TEXT
    try:
        return slot.data.decode("utf-8")
    except UnicodeDecodeError:
        return f"（{len(slot.data)} バイト）"


async def run(ctx: NodeContext) -> NodeResult:
    """開始ノードの出力（チャットでは質問）を置き、受け取ったものを記録する。

    Parameters
    ----------
    ctx : NodeContext
        ノードを動かすときに渡すもの。

    Returns
    -------
    NodeResult
        チャットでは質問。それ以外は空の文章。
    """
    request = ctx.request
    question = ctx.state.question
    if ctx.flow.kind == "chat":
        ctx.step.outputs = [
            item("質問（次のノードへ）", question),
            item("添付ファイル", _file_text(request, SLOT_ATTACHMENT)),
            item("会話履歴", _slot_text(request, SLOT_HISTORY)),
            item("textData", _slot_text(request, SLOT_TEXTDATA)),
        ]
    else:
        params = ", ".join(f"{k}={v}" for k, v in sorted(request.params.items()))
        ctx.step.outputs = [
            item("ファイル（file）", _file_text(request, SLOT_FILE)),
            item("パラメータ", params or NONE_TEXT),
        ]
    return NodeResult(NodeOutput(question))


SPEC = NodeSpec(
    outputs=(
        PortSpec("question", "質問", "text", "チャットに入力された質問"),
        PortSpec(
            "attachment", "添付ファイル", "file", "チャットで添付した先頭のファイル"
        ),
        PortSpec("history", "会話履歴", "history", "同じルームの過去のやり取り"),
        PortSpec(
            "textData", "付加情報", "textData", "ライブラリ作成やツールなどの設定"
        ),
        PortSpec("file", "ファイル", "file", "学習するファイル、または削除対象の ID"),
        PortSpec("parameters", "パラメータ", "parameters", "学習・同期のパラメータ"),
    ),
    type=TYPE,
    config_keys=CONFIG_KEYS,
    parse_config=parse_config,
    run=run,
    accepts_source=False,
)
