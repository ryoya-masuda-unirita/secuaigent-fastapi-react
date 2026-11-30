"""登録する版4グラフの検索ノードを動かし、Context JSON を標準出力に返す。"""

import json
import os
import sys
import tempfile
from pathlib import Path

from waha_emulator.studio.context import WorkflowRequest
from waha_emulator.studio.flow import compile_flow, parse_flow
from waha_emulator.studio.nodes.retrieval import retrieve


def main() -> None:
    """標準入力の定義と質問から、現行の検索処理を実行する。"""
    payload = json.load(sys.stdin)
    flow = parse_flow(payload["workflow"])
    node = next(node for node in flow.nodes if node.type == "retrieval")
    plan = compile_flow(flow, os.environ)[node.id]
    request = WorkflowRequest(service_id=flow.service_ids[0], params={}, inputs={}, stream=None)
    with tempfile.TemporaryDirectory(prefix="spec-retrieval-") as directory:
        output = retrieve(plan, request, payload["question"], Path(directory), None)
        print(output.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
