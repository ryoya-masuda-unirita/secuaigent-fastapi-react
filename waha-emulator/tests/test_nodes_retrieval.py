"""検索ノード（検索アダプタの呼び方）と、検索 → 生成AI のワークフローのテスト。

DB・埋め込み API には接続しない。core の検索のうち、DB への問い合わせ（ベクトル検索）と
クエリの埋め込みだけを偽物に差し替え、検索アダプタ → RAG Context JSON → 生成AIアダプタ
（echo）の流れを通しで確かめる。
"""

import json
import logging
from pathlib import Path
from typing import Any

import pytest
from retrieval_adapter.constants import RetrievalPropertyIds

from tests.retrieval_fakes import SOURCE_PATH, FakeSearchClient, runtime_factory
from waha_emulator.nodes.retrieval import (
    FAILED_PREFIX,
    VIEW_NAME,
    RetrievalPlan,
    build_job,
    compile_plan,
    contexts_text,
    retrieve,
)
from waha_emulator.servicerun.sessions import SLOT_QUESTION, SLOT_TEXTDATA, SlotFile
from waha_emulator.workflows.context import RuntimeDeps, WorkflowError, WorkflowRequest
from waha_emulator.workflows.engine import FlowWorkflow
from waha_emulator.workflows.flow import FlowNode, compile_flow, parse_flow
from waha_emulator.workflows.validation import GraphError

QUESTION = "出張旅費の精算期限は？"
ECHO = {
    "VENDOR": "Echo",
    "URL": "http://echo.invalid",
    "API_KEY": "echo",
    "MODEL_NAME": "echo",
}
RETRIEVAL_PROPERTIES = {
    "VENDOR": "Echo",
    "URL": "http://echo.invalid",
    "API_KEY": "echo",
    "MODEL_NAME": "echo",
    "VDB_VENDOR": "PostgreSQL(PGVector)",
    "VDB_URL": "db.invalid:5432",
    "VDB_USER_NAME": "user",
    "VDB_PASSWORD": "password",
    "VDB_DATABASE_NAME": "appdb",
    "VDB_TABLE_NAME": "vectors",
    "SEARCH_COUNT": "2",
}


def _plan(**properties: Any) -> RetrievalPlan:
    """検索ノードの、アダプタを動かす定義を作る。

    Parameters
    ----------
    **properties : Any
        接続のプロパティを上書きする値。

    Returns
    -------
    RetrievalPlan
        定義。
    """
    node = FlowNode(
        "ret",
        "retrieval",
        "検索",
        config={"properties": {**RETRIEVAL_PROPERTIES, **properties}},
    )
    return compile_plan(node, {})


def _rag_flow(retrieval_properties: dict[str, str]) -> dict[str, Any]:
    """開始 → 検索 → 生成AI（資料を引用）→ 終了 の定義を作る。

    Parameters
    ----------
    retrieval_properties : dict[str, str]
        検索ノードの接続のプロパティ。

    Returns
    -------
    dict[str, Any]
        保存の形（JSON の値）の定義。
    """
    return {
        "version": 3,
        "id": "rag",
        "name": "RAG",
        "serviceIds": ["rag"],
        "nodes": [
            {"id": "start", "type": "start"},
            {
                "id": "ret",
                "type": "retrieval",
                "name": "検索",
                "config": {"properties": retrieval_properties},
            },
            {
                "id": "answer",
                "type": "llm",
                "name": "回答",
                "config": {"properties": dict(ECHO)},
            },
            {"id": "end", "type": "end"},
        ],
        "edges": [
            {"source": "start", "target": "ret"},
            {"source": "ret", "target": "answer"},
            {"source": "answer", "target": "end"},
        ],
    }


def _workflow(retrieval_properties: dict[str, str], client: Any) -> FlowWorkflow:
    """偽の DB・埋め込みで動く、検索 → 生成AI のワークフローを作る。

    Parameters
    ----------
    retrieval_properties : dict[str, str]
        検索ノードの接続のプロパティ。
    client : Any
        偽の問い合わせ（FakeSearchClient）。

    Returns
    -------
    FlowWorkflow
        ワークフロー。
    """
    flow = parse_flow(_rag_flow(retrieval_properties))
    return FlowWorkflow(
        flow,
        compile_flow(flow, {}),
        RuntimeDeps(retrieval_runtime_factory=runtime_factory(client)),
    )


def _request(inputs: dict[str, SlotFile]) -> WorkflowRequest:
    """ワークフローへの入力を作る。

    Parameters
    ----------
    inputs : dict[str, SlotFile]
        入力スロット。

    Returns
    -------
    WorkflowRequest
        入力。
    """
    return WorkflowRequest(service_id="rag", params={}, inputs=inputs, stream=None)


def _question() -> dict[str, SlotFile]:
    """質問だけの入力スロットを作る。

    Returns
    -------
    dict[str, SlotFile]
        入力スロット。
    """
    return {SLOT_QUESTION: SlotFile("q.txt", "text/plain", QUESTION.encode())}


def test_compile_plan_accepts_names_and_ids() -> None:
    """検索の接続は名前でも ID でも書け、ID に直して持つこと"""
    by_id = _plan(VENDOR="1", VDB_VENDOR="1").properties
    by_name = _plan().properties

    assert by_id[RetrievalPropertyIds.VENDOR] == "1"
    assert by_id[RetrievalPropertyIds.VDB_VENDOR] == "1"
    assert by_id[RetrievalPropertyIds.VDB_TABLE_NAME] == "vectors"
    assert by_name[RetrievalPropertyIds.VENDOR] == "99"
    assert _plan().describe() == "vendor=Echo, model=echo"


@pytest.mark.parametrize(
    ("properties", "message"),
    [
        ({"OUTPUT_DIR": "C:\\x"}, "OUTPUT_DIR"),
        ({"TEXT_DATA_JSON_FILE_PATH": "/x"}, "TEXT_DATA_JSON_FILE_PATH"),
        ({"NOPE": "1"}, "未知のプロパティ"),
        ({"VDB_VENDOR": "Oracle"}, "VDB_VENDOR"),
        ({"SEARCH_COUNT": "x"}, "検索クエリ数"),
        ({"VDB_PASSWORD": "${MISSING_VDB_PASSWORD}"}, "MISSING_VDB_PASSWORD"),
    ],
)
def test_compile_plan_rejects_invalid_properties(
    properties: dict[str, str], message: str
) -> None:
    """検索の接続が不正なら、保存の時点でノード名・理由付きで失敗すること"""
    with pytest.raises(GraphError, match=message) as info:
        _plan(**properties)

    assert "ノード「ret」" in str(info.value)


def test_build_job_passes_query_output_dir_and_text_data(tmp_path: Path) -> None:
    """検索文字列を index 0 の文字の列にし、出力先と textData をプロパティで渡すこと"""
    text_data = tmp_path / "textData.json"

    job = build_job(_plan(), QUESTION, tmp_path, text_data)

    assert [(c.index, c.col_type.name) for c in job.columns] == [(0, "CHAR")]
    assert job.record[0].s == QUESTION
    assert job.properties[RetrievalPropertyIds.OUTPUT_DIR] == str(tmp_path)
    assert job.properties[RetrievalPropertyIds.TEXT_DATA_JSON_FILE_PATH] == str(
        text_data
    )
    without = build_job(_plan(), QUESTION, tmp_path, None)
    assert RetrievalPropertyIds.TEXT_DATA_JSON_FILE_PATH not in without.properties


def test_retrieve_writes_rag_context_json(tmp_path: Path) -> None:
    """検索アダプタが RAG Context JSON を書き、textData も同じディレクトリに置くこと"""
    client = FakeSearchClient()
    inputs = {
        **_question(),
        SLOT_TEXTDATA: SlotFile("t.json", "application/json", b"{}"),
    }

    path = retrieve(
        _plan(), _request(inputs), QUESTION, tmp_path, runtime_factory(client)
    )

    assert path == tmp_path / VIEW_NAME
    text, count = contexts_text(path)
    assert count == 2
    assert "5営業日以内" in text
    assert (tmp_path / "textData.json").read_bytes() == b"{}"
    [(target, vector, max_results)] = client.calls
    assert (target.endpoint, target.table_name, max_results) == (
        "db.invalid:5432",
        "vectors",
        2,
    )
    assert vector == (0.5, 0.25)


def test_contexts_text_rejects_unreadable_output(tmp_path: Path) -> None:
    """検索の出力が RAG Context JSON として読めなければ WorkflowError になること"""
    path = tmp_path / VIEW_NAME
    path.write_text('{"contexts": "x"}', encoding="utf-8")

    with pytest.raises(WorkflowError, match="読めません"):
        contexts_text(path)


async def test_run_retrieval_then_generative_ai(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """質問で検索 → RAG Context JSON → 生成AI の順に動き、検索したチャンクが引用資料になること"""
    client = FakeSearchClient()
    workflow = _workflow(dict(RETRIEVAL_PROPERTIES), client)

    with caplog.at_level(logging.INFO):
        output = await workflow.run(_request(_question()))

    body = json.loads(output)
    assert body["answer"].endswith(QUESTION)
    # 元ファイルのパスがないチャンクは、生成AIアダプタが sourceRef（ここではチャンク ID）で補う
    assert body["filepaths"] == [SOURCE_PATH, "chunk-2"]
    contents = [r["content"] for r in body["references"]]
    assert len(contents) == 2
    assert "RAG_CONTEXT_BEGIN id=chunk-1" in contents[0]
    assert "5営業日以内" in contents[0]
    messages = [r.getMessage() for r in caplog.records]
    step1 = next(i for i, m in enumerate(messages) if m.startswith("node retrieval:"))
    done = next(
        i for i, m in enumerate(messages) if "node retrieval finished: contexts=2" in m
    )
    step2 = next(i for i, m in enumerate(messages) if m.startswith("node llm:"))
    assert step1 < done < step2
    assert "outputType=1" in messages[step2]
    assert any("core retrieval finished: ids=2" in m for m in messages)
    assert "password" not in " ".join(messages)


async def test_run_retrieval_failure_stops_before_generative_ai() -> None:
    """検索アダプタが失敗したら、ノード名付きの「検索アダプタの実行に失敗しました」になり、生成AIは動かないこと"""
    properties = {**RETRIEVAL_PROPERTIES}
    del properties["VDB_PASSWORD"]
    workflow = _workflow(properties, FakeSearchClient())

    trace = await workflow.run_traced(_request(_question()))

    assert trace.output is None
    assert trace.error is not None
    assert trace.error.startswith(f"ノード「検索」: {FAILED_PREFIX}")
    assert "property 42 PostgreSQL password" in trace.error
    assert [step.node.id for step in trace.steps] == ["start", "ret"]
