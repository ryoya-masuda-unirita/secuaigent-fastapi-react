"""版 4 のノード入出力とデータ線の検証。"""

from collections.abc import Mapping, Sequence
from typing import Any

from waha_emulator.studio.nodes import NODES
from waha_emulator.studio.validation import GraphError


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
        source_type = next(
            (port.type for port in NODES[nodes[source]].outputs if port.id == output),
            None,
        )
        target_type = next(
            (
                port.type
                for port in NODES[nodes[target]].inputs
                if port.id == input_port
            ),
            None,
        )
        if source_type is None or target_type is None or source_type != target_type:
            raise GraphError("接続する入出力の種類が一致しません")
        validate_source = NODES[nodes[target]].validate_input_source
        if validate_source is not None:
            validate_source(input_port, nodes[source], output)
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
        validate_inputs = NODES[node_type].validate_inputs
        if validate_inputs is not None:
            validate_inputs(
                frozenset(port for target, port in occupied if target == node_id)
            )
