"""版 4 のノード入出力とデータ線の検証。"""

from collections.abc import Mapping, Sequence
from typing import Any

from waha_emulator.studio.validation import GraphError

OUTPUT_PORTS: Mapping[str, Mapping[str, str]] = {
    "start": {
        "question": "text",
        "attachment": "file",
        "history": "history",
        "textData": "textData",
        "file": "file",
        "parameters": "parameters",
    },
    "llm": {"answer": "text"},
    "retrieval": {"text": "text", "documents": "documents"},
    "branch": {"true": "text", "false": "text"},
    "embedding": {"result": "result"},
    "end": {},
}
INPUT_PORTS: Mapping[str, Mapping[str, str]] = {
    "start": {},
    "llm": {
        "text": "text",
        "question": "text",
        "attachment": "file",
        "history": "history",
        "textData": "textData",
        "documents": "documents",
    },
    "retrieval": {"text": "text", "textData": "textData"},
    "branch": {"text": "text"},
    "embedding": {"file": "file", "parameters": "parameters"},
    "end": {"text": "text", "result": "result"},
}


def validate_data_edges(
    nodes: Mapping[str, str],
    control_edges: Sequence[Mapping[str, Any]],
    data_edges: Sequence[Mapping[str, Any]],
) -> None:
    """データ型、単一入力、実行経路上の参照と RAG の制約を確かめる。"""
    previous = {edge["target"]: edge for edge in control_edges}
    occupied: set[tuple[str, str]] = set()
    for edge in data_edges:
        if (
            set(edge) != {"kind", "source", "sourceHandle", "target", "targetHandle"}
            or edge.get("kind") != "data"
        ):
            raise GraphError(
                "データ線には接続元・接続先のノードと入出力を指定してください"
            )
        source, target = edge["source"], edge["target"]
        output, input_port = edge["sourceHandle"], edge["targetHandle"]
        if not all(isinstance(x, str) for x in (source, target, output, input_port)):
            raise GraphError("データ線のノードと入出力は文字列で指定してください")
        if source not in nodes or target not in nodes:
            raise GraphError("データ線のノードが存在しません")
        source_type = OUTPUT_PORTS[nodes[source]].get(output)
        target_type = INPUT_PORTS[nodes[target]].get(input_port)
        if source_type is None or target_type is None or source_type != target_type:
            raise GraphError("接続する入出力の種類が一致しません")
        if (
            nodes[target] == "llm"
            and input_port == "question"
            and (nodes[source] != "start" or output != "question")
        ):
            raise GraphError("元の質問には開始ノードの質問だけを接続できます")
        if (target, input_port) in occupied:
            raise GraphError("同じ入口には複数の線を接続できません")
        occupied.add((target, input_port))
        current = target
        visited: set[str] = set()
        source_control = None
        while current in previous and current not in visited:
            visited.add(current)
            source_control = previous[current]
            current = source_control["source"]
            if current == source:
                break
        if current != source or source == target:
            raise GraphError("実行経路より前のノードだけを入力にできます")
        if (
            nodes[source] == "branch"
            and source_control is not None
            and source_control.get("sourceHandle") != output
        ):
            raise GraphError("条件分岐の実行されない出口は接続できません")
    for node_id, node_type in nodes.items():
        if (
            node_type == "llm"
            and {(node_id, "documents"), (node_id, "attachment")} <= occupied
        ):
            raise GraphError("検索資料を使う生成AIには添付ファイルを接続できません")
