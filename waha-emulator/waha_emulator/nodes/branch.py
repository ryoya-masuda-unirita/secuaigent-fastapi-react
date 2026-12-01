"""条件分岐ノード（`branch`）。

前から来た文章を条件で調べ、「はい」（`true`）か「いいえ」（`false`）の線に分ける。
文章はそのまま次に渡す。値は大文字小文字を区別せず、`contains`・`equals` は前後の空白を
無視する。
"""

from collections.abc import Mapping
from typing import Any

from waha_emulator.workflows.context import (
    NodeContext,
    NodeResult,
    NodeSpec,
    PortSpec,
    WorkflowError,
    item,
)
from waha_emulator.workflows.validation import GraphError, text_value

TYPE = "branch"
CONFIG_KEYS = frozenset({"operator", "value", "source"})
MAX_VALUE_LENGTH = 20000
HANDLE_TRUE = "true"
HANDLE_FALSE = "false"
HANDLES = frozenset({HANDLE_TRUE, HANDLE_FALSE})
OPERATOR_CONTAINS = "contains"
OPERATOR_EQUALS = "equals"
OPERATOR_EMPTY = "empty"
OPERATORS = frozenset({OPERATOR_CONTAINS, OPERATOR_EQUALS, OPERATOR_EMPTY})
OPERATOR_TEXTS: Mapping[str, str] = {
    OPERATOR_CONTAINS: "「{value}」を含む",
    OPERATOR_EQUALS: "「{value}」と等しい",
    OPERATOR_EMPTY: "空",
}


def parse_config(raw: dict[str, Any], where: str) -> dict[str, Any]:
    """条件分岐ノードの設定（演算子・値）を検証する。

    Parameters
    ----------
    raw : dict[str, Any]
        JSON の `config`。
    where : str
        エラーメッセージに出す場所。

    Returns
    -------
    dict[str, Any]
        `operator`・`value`。

    Raises
    ------
    GraphError
        設定が不正なとき。
    """
    operator = raw.get("operator")
    if not isinstance(operator, str) or operator not in OPERATORS:
        raise GraphError(
            f"{where}: config.operator は {sorted(OPERATORS)} のどれかです"
        )
    if operator == OPERATOR_EMPTY:
        if "value" in raw:
            raise GraphError(f"{where}: operator が empty のとき value は書けません")
        return {"operator": operator, "value": ""}
    if "value" not in raw:
        raise GraphError(f"{where}: config.value が必要です")
    value = text_value(raw["value"], f"{where}.config.value", MAX_VALUE_LENGTH)
    return {"operator": operator, "value": value}


def evaluate(operator: str, actual: str, expected: str) -> bool:
    """条件分岐の条件を調べる（大文字小文字は区別しない）。

    Parameters
    ----------
    operator : str
        演算子（`contains`・`equals`・`empty`）。
    actual : str
        調べる文章。
    expected : str
        比べる値（`empty` では使わない。前後の空白は無視する）。

    Returns
    -------
    bool
        条件に合えば True（「はい」）。

    Raises
    ------
    WorkflowError
        未対応の演算子のとき（検証済みの定義では起きない）。
    """
    if operator == OPERATOR_EMPTY:
        return not actual.strip()
    if operator == OPERATOR_CONTAINS:
        return expected.strip().lower() in actual.lower()
    if operator == OPERATOR_EQUALS:
        return actual.strip().lower() == expected.strip().lower()
    raise WorkflowError(f"未対応の演算子です: {operator}")


async def run(ctx: NodeContext) -> NodeResult:
    """条件を調べ、受け取った文章を「はい」か「いいえ」の線へ渡す。

    Parameters
    ----------
    ctx : NodeContext
        ノードを動かすときに渡すもの。

    Returns
    -------
    NodeResult
        受け取った文章と、たどる線の出口。
    """
    operator, value = ctx.node.config["operator"], ctx.node.config["value"]
    given = ctx.given
    matched = evaluate(operator, given.text, value)
    ctx.step.inputs = [
        item("調べた文章", given.text),
        item("条件", OPERATOR_TEXTS[operator].format(value=value)),
    ]
    ctx.step.outputs = [
        item("結果", "はい" if matched else "いいえ"),
        item("次に渡した文章", given.text),
    ]
    return NodeResult(given, handle=HANDLE_TRUE if matched else HANDLE_FALSE)


SPEC = NodeSpec(
    inputs=(PortSpec("text", "判定する文章", "text", "条件と比べる文章"),),
    outputs=(
        PortSpec("true", "はい", "text", "条件に合った文章"),
        PortSpec("false", "いいえ", "text", "条件に合わなかった文章"),
    ),
    type=TYPE,
    config_keys=CONFIG_KEYS,
    parse_config=parse_config,
    run=run,
)
