"""データ線の型と実行経路の検証。"""

import pytest

from waha_emulator.workflows.flow_ports import validate_data_edges
from waha_emulator.workflows.validation import GraphError

NODES = {
    "start": "start",
    "route": "branch",
    "search": "retrieval",
    "answer": "llm",
    "end": "end",
    "other": "end",
}
CONTROL = [
    {"source": "start", "target": "route"},
    {"source": "route", "target": "search", "sourceHandle": "true"},
    {"source": "route", "target": "other", "sourceHandle": "false"},
    {"source": "search", "target": "answer"},
    {"source": "answer", "target": "end"},
]


def wire(source: str, output: str, target: str, input_port: str) -> dict[str, str]:
    """データ線を組み立てる。"""
    return {
        "kind": "data",
        "source": source,
        "sourceHandle": output,
        "target": target,
        "targetHandle": input_port,
    }


def test_allows_compatible_inputs_from_executed_ancestors() -> None:
    """開始から異なる入力へ分岐し、経路上の検索資料を渡せる。"""
    validate_data_edges(
        NODES,
        CONTROL,
        [
            wire("start", "question", "answer", "text"),
            wire("start", "history", "answer", "history"),
            wire("start", "question", "answer", "question"),
            wire("route", "true", "search", "text"),
            wire("search", "documents", "answer", "documents"),
        ],
    )


@pytest.mark.parametrize(
    "edges",
    [
        [wire("start", "history", "answer", "attachment")],
        [
            wire("start", "question", "answer", "text"),
            wire("search", "text", "answer", "text"),
        ],
        [wire("route", "false", "search", "text")],
        [wire("search", "text", "other", "text")],
        [wire("search", "text", "answer", "question")],
        [
            wire("search", "documents", "answer", "documents"),
            wire("start", "attachment", "answer", "attachment"),
        ],
    ],
)
def test_rejects_invalid_or_unavailable_inputs(edges: list[dict[str, str]]) -> None:
    """型違い、入力の重複、未実行の経路、RAG と添付の競合を拒否する。"""
    with pytest.raises(GraphError):
        validate_data_edges(NODES, CONTROL, edges)
