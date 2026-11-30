"""固定 RAG Context を現行の生成AI ノード経由でアダプターに渡す。"""

import json
import os
import sys
from pathlib import Path

from waha_emulator.servicerun.sessions import SLOT_QUESTION, SlotFile
from waha_emulator.studio.context import WorkflowRequest
from waha_emulator.studio.flow import FlowNode
from waha_emulator.studio.nodes.llm import compile_plan, generate


def main() -> None:
    """標準入力の質問・資料パスを使い、回答 JSON を標準出力に返す。"""
    payload = json.load(sys.stdin)
    context = Path(payload["context"]).resolve(strict=True)
    allowed = Path(payload["root"]).resolve(strict=True)
    if not context.is_relative_to(allowed):
        raise ValueError("context path is outside the allowed root")
    node = FlowNode(
        "answer", "llm", "回答", config={"properties": {
            "VENDOR": "AzureOpenAI",
            "URL": "${AZURE_OPENAI_ENDPOINT}",
            "API_KEY": "${AZURE_OPENAI_API_KEY}",
            "MODEL_NAME": "${AZURE_OPENAI_DEPLOYMENT}",
            "RAG_CONTEXT_JSON_ALLOW_ROOT": str(allowed),
        }},
    )
    plan = compile_plan(node, os.environ)
    request = WorkflowRequest(
        service_id="fixed-rag", params={}, stream=None,
        inputs={SLOT_QUESTION: SlotFile("question.txt", "text/plain", payload["question"].encode("utf-8"))},
    )
    print(generate(plan, request, context, None))


if __name__ == "__main__":
    main()
