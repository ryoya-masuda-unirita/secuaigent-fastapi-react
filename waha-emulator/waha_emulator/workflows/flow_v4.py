"""明示的な実行線・データ線を持つ版 4 の解析。"""

from typing import Any

from waha_emulator.workflows.flow import (
    ROOT_KEYS,
    FlowDataEdge,
    FlowDefinition,
    _edge,
    _node,
)
from waha_emulator.workflows.flow_ports import validate_data_edges
from waha_emulator.workflows.flow_validation import _check_structure, _flow_kind
from waha_emulator.workflows.service_ids import WorkflowKind, check_service_ids
from waha_emulator.workflows.validation import (
    GRAPH_ID_PATTERN,
    MAX_NAME_LENGTH,
    GraphError,
    service_ids_value,
    text_value,
)


def parse_flow_v4(data: Any) -> FlowDefinition:
    """版 4 の定義を検証し、実行順序と値の接続を別々に返す。"""
    if (
        not isinstance(data, dict)
        or type(data.get("version")) is not int
        or data["version"] != 4
    ):
        raise GraphError("版 4 のワークフローを指定してください")
    unknown = set(data) - ROOT_KEYS
    if unknown:
        raise GraphError(f"未知の項目です: {sorted(unknown)}")
    flow_id = data.get("id")
    if not isinstance(flow_id, str) or GRAPH_ID_PATTERN.fullmatch(flow_id) is None:
        raise GraphError("id の形式が不正です")
    name = text_value(data.get("name"), "name", MAX_NAME_LENGTH)
    service_ids = service_ids_value(data.get("serviceIds"))
    raw_nodes, raw_edges = data.get("nodes"), data.get("edges")
    if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
        raise GraphError("nodes と edges は配列にしてください")
    for raw in raw_nodes:
        if (
            isinstance(raw, dict)
            and isinstance(raw.get("config"), dict)
            and {"source", "includeQuestion", "includeHistory", "includeAttachment"}
            & set(raw["config"])
        ):
            raise GraphError(
                "版 4 では入力元・チェックの代わりにデータ線を使ってください"
            )
    nodes = tuple(_node(raw, i) for i, raw in enumerate(raw_nodes))
    controls: list[dict[str, Any]] = []
    data_edges: list[dict[str, Any]] = []
    for raw in raw_edges:
        if not isinstance(raw, dict) or raw.get("kind") not in ("control", "data"):
            raise GraphError("線の種類は control または data にしてください")
        if raw["kind"] == "control":
            controls.append({k: v for k, v in raw.items() if k != "kind"})
        else:
            data_edges.append(raw)
    edges = tuple(_edge(edge, i) for i, edge in enumerate(controls))
    _check_structure(nodes, edges)
    kind = _flow_kind(nodes, edges)
    validate_data_edges({node.id: node.type for node in nodes}, controls, data_edges)
    by_id = {node.id: node for node in nodes}
    for edge in data_edges:
        if edge["source"] == next(n.id for n in nodes if n.type == "start"):
            if kind == WorkflowKind.CHAT and edge["sourceHandle"] in {
                "file",
                "parameters",
            }:
                raise GraphError("チャットでは学習用の出力を接続できません")
            if kind != WorkflowKind.CHAT and edge["sourceHandle"] not in {
                "file",
                "parameters",
            }:
                raise GraphError("学習・同期・削除ではチャット用の出力を接続できません")
        target = by_id[edge["target"]]
        if target.type == "end":
            if target.config.get("fixedText") is not None:
                raise GraphError("固定文の終了ノードにはデータ線を接続できません")
            expected = "text" if kind == WorkflowKind.CHAT else "result"
            if edge["targetHandle"] != expected:
                raise GraphError("ワークフローの種類と終了ノードの入力が一致しません")
    parsed_data = tuple(
        FlowDataEdge(e["source"], e["sourceHandle"], e["target"], e["targetHandle"])
        for e in data_edges
    )
    flow = FlowDefinition(flow_id, name, service_ids, nodes, edges, kind, parsed_data)
    check_service_ids(service_ids, kind, flow.uses_placeholder())
    return flow
