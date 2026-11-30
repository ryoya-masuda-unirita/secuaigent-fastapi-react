"""版 3 の接続を、実行線と明示的なデータ線に変換する。"""

from copy import deepcopy
from typing import Any

from waha_emulator.studio.flow import parse_flow
from waha_emulator.studio.service_ids import WorkflowKind
from waha_emulator.studio.validation import GraphError


def migrate_v3(data: dict[str, Any]) -> dict[str, Any]:
    """検証済みの旧定義を複製し、既存動作に対応する版 4 の線を作る。"""
    if type(data.get("version")) is not int or data["version"] != 3:
        raise GraphError("移行できるのは版 3 のワークフローです")
    flow = parse_flow(data)
    result = deepcopy(data)
    result["version"] = 4
    result["edges"] = []
    for edge in flow.edges:
        control: dict[str, Any] = {
            "kind": "control",
            "source": edge.source,
            "target": edge.target,
        }
        if edge.handle is not None:
            control["sourceHandle"] = edge.handle
        result["edges"].append(control)

    nodes = {node.id: node for node in flow.nodes}
    start = flow.start().id

    def connect(source: str, output: str, target: str, input_port: str) -> None:
        result["edges"].append(
            {
                "kind": "data",
                "source": source,
                "sourceHandle": output,
                "target": target,
                "targetHandle": input_port,
            }
        )

    def text_origin(node_id: str) -> str | None:
        node = nodes[node_id]
        source = node.config.get("source") or flow.previous_id(node_id)
        while source is not None and nodes[source].type in {"retrieval", "branch"}:
            node = nodes[source]
            source = node.config.get("source") or flow.previous_id(source)
        return source

    def prior_retrieval(node_id: str) -> str | None:
        source = flow.previous_id(node_id)
        while source is not None:
            if nodes[source].type == "retrieval":
                return source
            source = flow.previous_id(source)
        return None

    def text_port(source: str, target: str) -> str:
        kind = nodes[source].type
        if kind == "branch":
            edge = next(
                e for e in flow.edges if e.source == source and e.target == target
            )
            return edge.handle or ""
        return {
            "start": "question",
            "llm": "answer",
            "retrieval": "text",
            "embedding": "result",
        }[kind]

    for node in flow.nodes:
        config = next(n for n in result["nodes"] if n["id"] == node.id).setdefault(
            "config", {}
        )
        old_source = node.config.get("source")
        for key in ("source", "includeQuestion", "includeHistory", "includeAttachment"):
            config.pop(key, None)
        if node.type == "start":
            continue
        previous = flow.previous_id(node.id)
        if previous is None:
            continue
        if node.type == "embedding":
            connect(start, "file", node.id, "file")
            connect(start, "parameters", node.id, "parameters")
            continue
        if node.type == "end" and flow.kind != WorkflowKind.CHAT:
            connect(previous, "result", node.id, "result")
            continue
        if not (node.type == "end" and node.config.get("fixedText") is not None):
            source = old_source or previous
            if node.type == "end" and nodes[source].type in {"retrieval", "branch"}:
                # 旧版は素通しノードも回答 JSON・引用を引き継いだ。新版の
                # 文章出口は文章だけなので、旧回答を生成した出口につなぐ。
                origin = text_origin(node.id)
                if origin is not None and nodes[origin].type == "llm":
                    source = origin
            connect(source, text_port(source, node.id), node.id, "text")
        if node.type in {"llm", "retrieval"}:
            connect(start, "textData", node.id, "textData")
        if node.type == "llm":
            retrieval = prior_retrieval(node.id)
            if retrieval is not None:
                connect(retrieval, "documents", node.id, "documents")
            if node.config.get("includeQuestion") and text_origin(node.id) != start:
                connect(start, "question", node.id, "question")
            if node.config.get("includeHistory"):
                connect(start, "history", node.id, "history")
            if node.config.get("includeAttachment") and retrieval is None:
                connect(start, "attachment", node.id, "attachment")
    return result
