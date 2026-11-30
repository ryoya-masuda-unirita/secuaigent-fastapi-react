"""明示されたデータ線だけを新版のアダプタに渡す。"""

import json
import os
from typing import Any

from tests.studio_support import flow_data
from waha_emulator.servicerun.sessions import (
    SLOT_ATTACHMENT,
    SLOT_HISTORY,
    SLOT_QUESTION,
    SLOT_TEXTDATA,
    SlotFile,
)
from waha_emulator.studio.context import WorkflowRequest
from waha_emulator.studio.engine import FlowWorkflow
from waha_emulator.studio.flow import compile_flow
from waha_emulator.studio.flow_migration import migrate_v3
from waha_emulator.studio.flow_v4 import parse_flow_v4
from waha_emulator.studio.nodes import llm


def _slot(text: str) -> SlotFile:
    return SlotFile("sample.txt", "text/plain", text.encode())


async def test_v4_only_passes_wired_slots_and_can_add_original_question(
    monkeypatch: Any,
) -> None:
    """各ノードで線を引いた添付・履歴・付加情報・元質問だけを受け取る。"""
    graph = migrate_v3(flow_data())
    graph["edges"] = [
        e
        for e in graph["edges"]
        if not (e.get("target") == "polish" and e.get("targetHandle") == "textData")
    ]
    graph["edges"].extend(
        [
            {
                "kind": "data",
                "source": "start",
                "sourceHandle": "history",
                "target": "draft",
                "targetHandle": "history",
            },
            {
                "kind": "data",
                "source": "start",
                "sourceHandle": "attachment",
                "target": "draft",
                "targetHandle": "attachment",
            },
            {
                "kind": "data",
                "source": "start",
                "sourceHandle": "question",
                "target": "polish",
                "targetHandle": "question",
            },
        ]
    )
    calls: list[WorkflowRequest] = []

    def generate(_plan: Any, request: WorkflowRequest, *_args: Any) -> str:
        calls.append(request)
        return json.dumps({"answer": f"回答{len(calls)}"})

    monkeypatch.setattr(llm, "generate", generate)
    flow = parse_flow_v4(graph)
    request = WorkflowRequest(
        service_id="polish",
        params={},
        stream=None,
        inputs={
            SLOT_QUESTION: _slot("元質問"),
            SLOT_ATTACHMENT: _slot("添付"),
            SLOT_HISTORY: _slot("[]"),
            SLOT_TEXTDATA: _slot("{}"),
        },
    )
    output = await FlowWorkflow(flow, compile_flow(flow, os.environ)).run(request)
    assert json.loads(output)["answer"] == "回答2"
    assert set(calls[0].inputs) == {
        SLOT_QUESTION,
        SLOT_ATTACHMENT,
        SLOT_HISTORY,
        SLOT_TEXTDATA,
    }
    assert set(calls[1].inputs) == {SLOT_QUESTION}
    prompt = calls[1].inputs[SLOT_QUESTION].data.decode()
    assert "元質問" in prompt and "回答1" in prompt


async def test_v4_unconnected_text_does_not_leak_previous_value(
    monkeypatch: Any,
) -> None:
    """制御線があっても文章のデータ線を外すと前段の値は渡らない。"""
    graph = migrate_v3(flow_data())
    graph["edges"] = [
        e
        for e in graph["edges"]
        if not (e.get("target") == "polish" and e.get("targetHandle") == "text")
    ]
    calls: list[WorkflowRequest] = []

    def generate(_plan: Any, request: WorkflowRequest, *_args: Any) -> str:
        calls.append(request)
        return json.dumps({"answer": "前段の秘密"})

    monkeypatch.setattr(llm, "generate", generate)
    flow = parse_flow_v4(graph)
    request = WorkflowRequest(
        service_id="polish",
        params={},
        stream=None,
        inputs={SLOT_QUESTION: _slot("質問")},
    )
    await FlowWorkflow(flow, compile_flow(flow, os.environ)).run(request)
    assert "前段の秘密" not in calls[1].inputs[SLOT_QUESTION].data.decode()


async def test_v4_graph_can_be_saved_reloaded_and_run() -> None:
    """版 4 のデータ線が保存・再読込後も試し実行に反映される。"""
    from tests.fake_store import MemoryStore
    from tests.studio_support import chat_flow_data
    from waha_emulator.studio.service import RunInputs, StudioService

    store = MemoryStore()
    service = StudioService(store, environ=os.environ)
    graph = migrate_v3(chat_flow_data("chat"))
    service.create(graph)
    reloaded = StudioService(store, environ=os.environ)
    reloaded.load()
    result = await reloaded.run("chat", RunInputs(question="接続テスト"))
    assert result["error"] is None
    assert "接続テスト" in result["output"]


async def test_migrated_v3_matches_old_runtime_inputs(monkeypatch: Any) -> None:
    """旧設定から移した線が、元のワークフローと同じ入力を渡す。"""
    from waha_emulator.studio.flow import parse_flow

    original = flow_data()
    next(n for n in original["nodes"] if n["id"] == "draft")["config"].update(
        includeHistory=True, includeAttachment=True
    )
    next(n for n in original["nodes"] if n["id"] == "polish")["config"].update(
        includeQuestion=True
    )
    records: list[dict[str, bytes]] = []

    def generate(_plan: Any, request: WorkflowRequest, *_args: Any) -> str:
        records.append({name: slot.data for name, slot in request.inputs.items()})
        return json.dumps({"answer": "共通の回答"})

    monkeypatch.setattr(llm, "generate", generate)
    request = WorkflowRequest(
        service_id="polish",
        params={},
        stream=None,
        inputs={
            SLOT_QUESTION: _slot("質問"),
            SLOT_ATTACHMENT: _slot("添付"),
            SLOT_HISTORY: _slot("[]"),
            SLOT_TEXTDATA: _slot("{}"),
        },
    )
    for graph in (original, migrate_v3(original)):
        flow = parse_flow(graph)
        await FlowWorkflow(flow, compile_flow(flow, os.environ)).run(request)
    assert records[:2] == records[2:]
