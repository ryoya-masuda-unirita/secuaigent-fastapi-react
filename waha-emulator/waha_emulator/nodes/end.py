"""終了ノード（`end`）。

受け取った文章を、server-local に返す回答（outputfile の中身）にする。複数置ける
（たどり着いた終了が回答になる）。

- 決まった文（`fixedText`）があれば、それを回答にする
- 受け取ったものが、そのまま回答にするもの（生成AI の回答の JSON、埋め込みの TSV）なら、
  そのまま返す
- それ以外（開始の質問など）は、文章を回答の JSON にする
"""

import json
from typing import Any

from waha_emulator.workflows.context import (
    NodeContext,
    NodeResult,
    NodeSpec,
    PortSpec,
    item,
)
from waha_emulator.workflows.validation import GraphError, text_value

TYPE = "end"
CONFIG_KEYS = frozenset({"source", "fixedText"})
MAX_TEXT_LENGTH = 20000


def parse_config(raw: dict[str, Any], where: str) -> dict[str, Any]:
    """終了ノードの設定（決まった文）を検証する。

    Parameters
    ----------
    raw : dict[str, Any]
        JSON の `config`。
    where : str
        エラーメッセージに出す場所。

    Returns
    -------
    dict[str, Any]
        `fixedText`（書かなければ None）。

    Raises
    ------
    GraphError
        決まった文が空・長すぎる、または `source` と一緒に書いたとき。
    """
    if "fixedText" not in raw:
        return {"fixedText": None}
    if raw.get("source") is not None:
        raise GraphError(f"{where}: fixedText と source は同時に書けません")
    text = text_value(raw["fixedText"], f"{where}.config.fixedText", MAX_TEXT_LENGTH)
    return {"fixedText": text}


def answer_json(answer: str) -> str:
    """回答の文字列から、チャットの回答の JSON（outputfile の形）を作る。

    Parameters
    ----------
    answer : str
        回答の文字列。

    Returns
    -------
    str
        `answer`・`filepaths`・`references`・`imageExplanations` を持つ JSON。
    """
    return json.dumps(
        {"answer": answer, "filepaths": [], "references": [], "imageExplanations": []},
        ensure_ascii=False,
    )


async def run(ctx: NodeContext) -> NodeResult:
    """終了ノードの出力（server-local に返す outputfile の中身）を作る。

    Parameters
    ----------
    ctx : NodeContext
        ノードを動かすときに渡すもの。

    Returns
    -------
    NodeResult
        受け取ったものと、outputfile の中身（`final`）。
    """
    fixed = ctx.node.config.get("fixedText")
    given = ctx.given
    if fixed is not None:
        ctx.step.inputs = [item("決まった文", fixed)]
        output = answer_json(fixed)
    else:
        ctx.step.inputs = [item("回答にした文章", given.text)]
        output = given.raw if given.raw is not None else answer_json(given.text)
    ctx.step.outputs = [item("回答（server-local に返す中身）", output)]
    return NodeResult(given, final=output)


SPEC = NodeSpec(
    inputs=(
        PortSpec("text", "回答する文章", "text", "回答として返す文章"),
        PortSpec("result", "操作結果", "result", "学習・同期・削除の結果"),
    ),
    type=TYPE,
    config_keys=CONFIG_KEYS,
    parse_config=parse_config,
    run=run,
)
