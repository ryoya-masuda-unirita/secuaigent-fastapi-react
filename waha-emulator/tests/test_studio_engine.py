import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from generative_ai_core.chat.models import CoreChatRequest, CoreChatResult

from tests.conftest import ScriptedProvider
from tests.retrieval_fakes import FakeSearchClient
from tests.retrieval_fakes import runtime_factory as _runtime_factory
from tests.studio_support import ECHO_PROPERTIES, flow_data, rag_check_flow_data
from waha_emulator.servicerun.sessions import (
    SLOT_ATTACHMENT,
    SLOT_HISTORY,
    SLOT_QUESTION,
    SLOT_TEXTDATA,
    SlotFile,
)
from waha_emulator.studio.context import RuntimeDeps, WorkflowError, WorkflowRequest
from waha_emulator.studio.engine import FlowWorkflow
from waha_emulator.studio.flow import compile_flow, parse_flow
from waha_emulator.studio.nodes.branch import evaluate as _evaluate
from waha_emulator.studio.nodes.llm import compose_prompt
from waha_emulator.studio.nodes.retrieval import (
    OUTPUT_MISSING_MESSAGE as RETRIEVAL_OUTPUT_MISSING_MESSAGE,
)
from waha_emulator.studio.nodes.retrieval import VIEW_NAME

ECHO = dict(ECHO_PROPERTIES)
QUESTION = "出張旅費の精算期限は？"
HISTORY = [
    {"role": "user", "content": "前の質問"},
    {"role": "assistant", "content": "前の回答"},
]


@dataclass
class SequenceProvider(ScriptedProvider):
    """呼び出しごとに、決めた回答を順に返す偽のプロバイダ。"""

    answers: list[str] = field(default_factory=list)

    def respond(self, request: CoreChatRequest) -> CoreChatResult:
        """今回の呼び出しの回答を決めてから、決まった動き（差分の送出・記録）に任せる。

        Parameters
        ----------
        request : CoreChatRequest
            core の chat のリクエスト。

        Returns
        -------
        CoreChatResult
            回答。
        """
        self.reasoning = [self.answers[len(self.received)]]
        return super().respond(request)


def _slot(data: str, filename: str = "x.txt") -> SlotFile:
    """文字列から、スロットのファイルを作る。

    Parameters
    ----------
    data : str
        中身。
    filename : str
        ファイル名。

    Returns
    -------
    SlotFile
        スロットのファイル。
    """
    return SlotFile(filename, "text/plain", data.encode())


def _request(inputs: dict[str, SlotFile] | None = None) -> WorkflowRequest:
    """ワークフローへの入力を作る（質問だけが既定）。

    Parameters
    ----------
    inputs : dict[str, SlotFile] | None
        入力スロット。None なら質問だけ。

    Returns
    -------
    WorkflowRequest
        入力。
    """
    return WorkflowRequest(
        service_id="flow",
        params={},
        inputs=inputs if inputs is not None else {SLOT_QUESTION: _slot(QUESTION)},
        stream=None,
    )


def _workflow(
    data: dict[str, Any],
    provider: ScriptedProvider,
    search: FakeSearchClient | None = None,
) -> FlowWorkflow:
    """定義から、偽のプロバイダ（と、あれば偽の検索）で動くワークフローを作る。

    Parameters
    ----------
    data : dict[str, Any]
        版 3 の定義。
    provider : ScriptedProvider
        偽のプロバイダ。
    search : FakeSearchClient | None
        偽のベクトル検索。None なら、検索を使わない。

    Returns
    -------
    FlowWorkflow
        ワークフロー。
    """
    flow = parse_flow(data)
    return FlowWorkflow(
        flow,
        compile_flow(flow, os.environ),
        RuntimeDeps(
            chat_runtime_factory=provider.chat_runtime_factory,
            retrieval_runtime_factory=(
                None if search is None else _runtime_factory(search)
            ),
        ),
    )


def _node(data: dict[str, Any], node_id: str) -> dict[str, Any]:
    """ID でノードを取り出す。

    Parameters
    ----------
    data : dict[str, Any]
        定義。
    node_id : str
        ノードの ID。

    Returns
    -------
    dict[str, Any]
        ノード。
    """
    return next(n for n in data["nodes"] if n["id"] == node_id)


async def test_run_passes_previous_answer_along_the_line() -> None:
    """推敲: 線に沿って、1 回目の答えが 2 回目に渡り、最終回答は 2 回目の答えになること"""
    provider = SequenceProvider(answers=["下書きの本文", "推敲した回答"])

    output = await _workflow(flow_data(), provider).run(_request())

    first, second = provider.received
    assert first.last_user_text() == f"次の質問に回答してください\n\n{QUESTION}"
    assert second.last_user_text() == "次の下書きの誤りを直してください\n\n下書きの本文"
    assert json.loads(output) == {
        "answer": "推敲した回答",
        "filepaths": [],
        "references": [],
        "imageExplanations": [],
    }


async def test_run_llm_without_instruction_sends_only_previous_text() -> None:
    """指示が空の生成AI は、前から来た文章（質問）だけを送ること（普通のチャット）"""
    data = flow_data()
    _node(data, "draft")["config"]["instruction"] = ""
    provider = SequenceProvider(answers=["a", "b"])

    await _workflow(data, provider).run(_request())

    assert provider.received[0].last_user_text() == QUESTION


async def test_run_include_question_sends_question_and_previous_output() -> None:
    """「元の質問も渡す」にチェックすると、元の質問と前のノードの出力を分けて送ること"""
    data = flow_data()
    _node(data, "polish")["config"]["includeQuestion"] = True
    provider = SequenceProvider(answers=["下書き", "最終"])

    await _workflow(data, provider).run(_request())

    assert provider.received[1].last_user_text() == (
        "次の下書きの誤りを直してください\n\n"
        f"【元の質問】\n{QUESTION}\n\n【前のノードの出力】\n下書き"
    )


async def test_run_include_question_is_ignored_right_after_start() -> None:
    """入力が開始ノード（質問そのもの）のときは、「元の質問も渡す」でも二重に送らないこと"""
    data = flow_data()
    _node(data, "draft")["config"]["includeQuestion"] = True
    provider = SequenceProvider(answers=["a", "b"])

    await _workflow(data, provider).run(_request())

    assert provider.received[0].last_user_text() == (
        f"次の質問に回答してください\n\n{QUESTION}"
    )


async def test_run_source_selects_an_earlier_node_instead_of_the_line() -> None:
    """入力にするノードに開始を選ぶと、直前の答えではなく質問を受け取ること"""
    data = flow_data()
    _node(data, "polish")["config"]["source"] = "start"
    provider = SequenceProvider(answers=["下書き", "最終"])

    await _workflow(data, provider).run(_request())

    assert provider.received[1].last_user_text() == (
        f"次の下書きの誤りを直してください\n\n{QUESTION}"
    )


async def test_run_end_with_source_returns_that_llm_answer_json() -> None:
    """終了の入力に、前の生成AI を選ぶと、その回答の JSON を返すこと"""
    data = flow_data()
    _node(data, "end")["config"] = {"source": "draft"}
    provider = SequenceProvider(answers=["下書き", "最終"])

    output = await _workflow(data, provider).run(_request())

    assert json.loads(output)["answer"] == "下書き"


async def test_run_end_right_after_start_returns_question_as_answer_json() -> None:
    """生成AI がなく、開始 → 終了だけなら、質問を回答の JSON にして返すこと"""
    data = flow_data()
    data["nodes"] = [n for n in data["nodes"] if n["type"] in ("start", "end")]
    data["edges"] = [{"source": "start", "target": "end"}]
    provider = SequenceProvider()

    output = await _workflow(data, provider).run(_request())

    assert json.loads(output)["answer"] == QUESTION
    assert provider.received == []


@pytest.mark.parametrize(
    ("flags", "expected_messages", "expects_attachment"),
    [
        ({}, 1, False),
        ({"includeHistory": True}, len(HISTORY) + 1, False),
        # 添付は、本文が別のメッセージとして付く
        ({"includeAttachment": True}, 2, True),
    ],
)
async def test_run_history_and_attachment_are_passed_only_when_checked(
    flags: dict[str, bool], expected_messages: int, expects_attachment: bool
) -> None:
    """会話履歴・添付ファイルは、チェックしたときだけ生成AI に渡ること"""
    data = flow_data()
    _node(data, "draft")["config"].update(flags)
    inputs = {
        SLOT_QUESTION: _slot(QUESTION),
        SLOT_HISTORY: _slot(json.dumps(HISTORY, ensure_ascii=False)),
        SLOT_ATTACHMENT: _slot("添付の本文", "memo.txt"),
    }
    provider = SequenceProvider(answers=["a", "b"])

    trace = await _workflow(data, provider).run_traced(_request(inputs))

    first = provider.received[0]
    assert len(first.messages) == expected_messages
    draft_inputs = {i["label"]: i["value"] for i in trace.steps[1].inputs}
    assert (draft_inputs["添付ファイル"] == "渡した") is expects_attachment
    assert (draft_inputs["会話履歴"] == "渡した") is ("includeHistory" in flags)


async def test_run_always_passes_text_data_to_llm_nodes() -> None:
    """textData は、チェックに関係なく、生成AI ノードに渡ること（保存先の検証・ストリームの指定を失わない）"""
    inputs = {
        SLOT_QUESTION: _slot(QUESTION),
        SLOT_TEXTDATA: _slot(json.dumps({"createLibrary": False})),
    }
    provider = SequenceProvider(answers=["a", "b"])

    trace = await _workflow(flow_data(), provider).run_traced(_request(inputs))

    assert json.loads(trace.output or "")["answer"] == "b"
    start_outputs = {o["label"]: o["value"] for o in trace.steps[0].outputs}
    assert start_outputs["textData"] == '{"createLibrary": false}'


async def test_run_traced_records_inputs_and_outputs_of_every_node() -> None:
    """試し実行の記録に、ノードごとの受け取ったもの・渡したものが、動いた順に入ること"""
    provider = SequenceProvider(answers=["下書き", "最終"])

    trace = await _workflow(flow_data(), provider).run_traced(_request())

    assert trace.error is None
    assert [step.node.id for step in trace.steps] == ["start", "draft", "polish", "end"]
    start, draft, polish, end = (step.to_json() for step in trace.steps)
    assert start["inputs"] == []
    assert [o["label"] for o in start["outputs"]] == [
        "質問（次のノードへ）",
        "添付ファイル",
        "会話履歴",
        "textData",
    ]
    assert start["outputs"][0]["value"] == QUESTION
    assert start["outputs"][1]["value"] == "なし"
    assert draft["inputs"][0] == {
        "label": "送った文章",
        "value": f"次の質問に回答してください\n\n{QUESTION}",
    }
    assert draft["outputs"] == [{"label": "答え", "value": "下書き"}]
    assert polish["outputs"] == [{"label": "答え", "value": "最終"}]
    assert end["inputs"] == [{"label": "回答にした文章", "value": "最終"}]
    assert json.loads(end["outputs"][0]["value"])["answer"] == "最終"


async def test_unconnected_retrieval_is_saved_but_not_executed() -> None:
    """仮置きした検索は保存でき、実行経路には影響しない。"""
    data = flow_data()
    retrieval = next(
        node for node in flow_data(retrieval=True)["nodes"] if node["id"] == "ret"
    )
    retrieval["config"]["properties"]["VDB_PASSWORD"] = "${NOT_CONFIGURED}"
    data["nodes"].append(retrieval)
    provider = SequenceProvider(answers=["下書き", "最終"])

    trace = await _workflow(data, provider).run_traced(_request())

    assert trace.error is None
    assert [step.node.id for step in trace.steps] == ["start", "draft", "polish", "end"]
    assert json.loads(trace.output or "")["answer"] == "最終"


async def test_run_traced_returns_error_and_steps_until_failure() -> None:
    """失敗したときは、例外にせず、理由と失敗したノードまでの記録を返すこと"""
    provider = ScriptedProvider(reasoning=[], error=RuntimeError("boom"))

    trace = await _workflow(flow_data(), provider).run_traced(_request())

    assert trace.output is None
    assert trace.error is not None
    assert trace.error.startswith(
        "ノード「下書き」: 生成AIアダプタの実行に失敗しました"
    )
    assert [step.node.id for step in trace.steps] == ["start", "draft"]
    assert trace.steps[-1].to_json()["error"].startswith("生成AIアダプタの実行に失敗")


async def test_run_traced_shortens_long_values() -> None:
    """記録の値が長すぎるときは、上限で切ること"""
    provider = SequenceProvider(answers=["あ" * 5000, "b"])

    trace = await _workflow(flow_data(), provider).run_traced(_request())

    shown = trace.steps[1].outputs[0]["value"]
    assert shown.endswith("（以下略）")
    assert len(shown) < 5000


async def test_run_rag_check_returns_answer_with_references_when_judge_says_ok() -> (
    None
):
    """根拠チェック: 判定が OK なら、入力に選んだ回答（引用元つき）が返り、判定にも資料が渡ること"""
    provider = SequenceProvider(answers=["精算は5営業日以内です", "OK"])
    search = FakeSearchClient()

    trace = await _workflow(rag_check_flow_data(), provider, search).run_traced(
        _request()
    )

    body = json.loads(trace.output or "")
    assert body["answer"] == "精算は5営業日以内です"
    assert len(body["references"]) == 2
    assert len(search.calls) == 1
    answer_prompt = provider.received[0]
    judge_prompt = provider.received[1].last_user_text()
    assert QUESTION in str(answer_prompt.messages)
    assert "精算は5営業日以内です" in judge_prompt
    assert "出張終了後5営業日以内に申請する" in str(provider.received[1])
    retrieval = {o["label"]: o["value"] for o in trace.steps[1].outputs}
    assert "資料（2 件）" in retrieval
    assert retrieval["次に渡した文章"] == QUESTION
    answer_inputs = {i["label"]: i["value"] for i in trace.steps[2].inputs}
    assert answer_inputs["資料"] == "2 件（引用して答える）"
    check = {o["label"]: o["value"] for o in trace.steps[4].outputs}
    assert check["結果"] == "はい"


async def test_run_rag_check_returns_fixed_text_when_judge_says_ng() -> None:
    """根拠チェック: 判定が NG なら、「いいえ」の終了の決まった文が、回答になること（引用元は付かない）"""
    provider = SequenceProvider(answers=["根拠のない回答", "NG"])

    output = await _workflow(rag_check_flow_data(), provider, FakeSearchClient()).run(
        _request()
    )

    assert json.loads(output) == {
        "answer": "根拠となる文書が見つからず、お答えできません",
        "filepaths": [],
        "references": [],
        "imageExplanations": [],
    }
    assert len(provider.received) == 2


async def test_run_branch_checks_previous_text_ignoring_case() -> None:
    """条件分岐は、前から来た文章を、大文字小文字を区別せず調べること"""
    provider = SequenceProvider(answers=["回答", "結論: ok です"])

    output = await _workflow(rag_check_flow_data(), provider, FakeSearchClient()).run(
        _request()
    )

    assert json.loads(output)["answer"] == "回答"


async def test_run_branch_on_question_selects_route() -> None:
    """質問で分岐し、「はい」「いいえ」でそれぞれ別の生成AI の答えが返ること"""
    data = flow_data()
    data["nodes"] = [
        {"id": "start", "type": "start"},
        {
            "id": "check",
            "type": "branch",
            "config": {"operator": "contains", "value": "緊急"},
        },
        {
            "id": "urgent",
            "type": "llm",
            "name": "緊急",
            "config": {"instruction": "急いで", "properties": ECHO},
        },
        {
            "id": "normal",
            "type": "llm",
            "name": "通常",
            "config": {"instruction": "丁寧に", "properties": ECHO},
        },
        {"id": "end-a", "type": "end"},
        {"id": "end-b", "type": "end"},
    ]
    data["edges"] = [
        {"source": "start", "target": "check"},
        {"source": "check", "target": "urgent", "sourceHandle": "true"},
        {"source": "check", "target": "normal", "sourceHandle": "false"},
        {"source": "urgent", "target": "end-a"},
        {"source": "normal", "target": "end-b"},
    ]
    urgent = SequenceProvider(answers=["すぐ対応します"])
    normal = SequenceProvider(answers=["承りました"])
    urgent_request = _request({SLOT_QUESTION: _slot("緊急: サーバーが落ちた")})

    first = await _workflow(data, urgent).run(urgent_request)
    second = await _workflow(data, normal).run(_request())

    assert json.loads(first)["answer"] == "すぐ対応します"
    assert urgent.received[0].last_user_text().startswith("急いで")
    assert json.loads(second)["answer"] == "承りました"
    assert normal.received[0].last_user_text().startswith("丁寧に")


def test_compose_prompt_joins_instruction_and_text() -> None:
    """送る文章: 指示と文章を空行でつなぎ、指示が空なら文章だけ、質問を渡すときは見出しで分けること"""
    assert compose_prompt("一言で", "本文", None) == "一言で\n\n本文"
    assert compose_prompt("  ", "本文", None) == "本文"
    assert compose_prompt("", "本文", "質問") == (
        "【元の質問】\n質問\n\n【前のノードの出力】\n本文"
    )


async def test_run_failure_prefixes_node_name() -> None:
    """生成AI の失敗理由に、ノードの名前が付き、そこで止まること"""
    provider = ScriptedProvider(reasoning=[], error=RuntimeError("boom"))

    with pytest.raises(
        WorkflowError, match=r"^ノード「下書き」: 生成AIアダプタの実行に失敗しました"
    ):
        await _workflow(flow_data(), provider).run(_request())

    assert len(provider.received) == 1


async def test_run_second_node_failure_names_second_node() -> None:
    """2 つ目の生成AI が失敗したら、その名前が付くこと（1 つ目の回答は、失敗にならない）"""

    @dataclass
    class FailOnSecond(SequenceProvider):
        """2 回目だけ失敗する偽のプロバイダ。"""

        def respond(self, request: CoreChatRequest) -> CoreChatResult:
            """2 回目の呼び出しで失敗する。

            Parameters
            ----------
            request : CoreChatRequest
                core の chat のリクエスト。

            Returns
            -------
            CoreChatResult
                1 回目の回答。

            Raises
            ------
            RuntimeError
                2 回目の呼び出しのとき。
            """
            if len(self.received) == 1:
                self.received.append(request)
                raise RuntimeError("second failed")
            return super().respond(request)

    provider = FailOnSecond(answers=["下書き"])

    with pytest.raises(
        WorkflowError, match=r"^ノード「推敲」: 生成AIアダプタの実行に失敗しました"
    ):
        await _workflow(flow_data(), provider).run(_request())


async def test_run_rejects_missing_question() -> None:
    """質問がない呼び出しを、質問がないという理由で失敗にすること"""
    with pytest.raises(WorkflowError, match="question がありません"):
        await _workflow(flow_data(), SequenceProvider()).run(_request({}))


async def test_run_rejects_question_that_is_not_utf8() -> None:
    """質問が UTF-8 でないとき、失敗にすること"""
    inputs = {SLOT_QUESTION: SlotFile("q.txt", "text/plain", b"\xff\xfe")}

    with pytest.raises(WorkflowError, match="UTF-8"):
        await _workflow(flow_data(), SequenceProvider()).run(_request(inputs))


async def test_run_retrieval_failure_names_retrieval_node() -> None:
    """検索アダプターが失敗したら、検索ノードの名前が付いた失敗になり、生成AI は動かないこと"""

    class _BrokenSearch(FakeSearchClient):
        """検索で失敗する偽の DB。"""

        def search(self, *args: object, **kwargs: object) -> list:  # type: ignore[type-arg]
            """必ず失敗する。

            Parameters
            ----------
            *args : object
                使わない。
            **kwargs : object
                使わない。

            Raises
            ------
            RuntimeError
                常に。
            """
            raise RuntimeError("db down")

    provider = SequenceProvider(answers=["a", "b"])

    with pytest.raises(
        WorkflowError, match=r"^ノード「検索」: 検索アダプタの実行に失敗しました"
    ):
        await _workflow(rag_check_flow_data(), provider, _BrokenSearch()).run(
            _request()
        )

    assert provider.received == []


@pytest.mark.parametrize(
    ("operator", "actual", "expected", "result"),
    [
        ("contains", "結論は OK です", "ok", True),
        ("contains", "NG", "OK", False),
        ("contains", "OK", "OK ", True),
        ("equals", " ok \n", "OK", True),
        ("equals", "OK です", "OK", False),
        ("empty", "", "", True),
        ("empty", " \n ", "", True),
        ("empty", "x", "", False),
    ],
)
def test_evaluate_conditions(
    operator: str, actual: str, expected: str, result: bool
) -> None:
    """条件の判定: 含む・等しいは大文字小文字を区別せず、等しいは前後の空白を無視し、empty は空白だけも空とすること"""
    assert _evaluate(operator, actual, expected) is result


def test_evaluate_rejects_unknown_operator() -> None:
    """未対応の演算子は、失敗にすること（検証済みの定義では起きない）"""
    with pytest.raises(WorkflowError, match="未対応の演算子"):
        _evaluate("starts", "a", "b")


async def test_run_retrieval_without_output_names_retrieval_node(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """検索アダプターが出力を書かなかったとき、検索ノードの名前つきの失敗になり、生成AI を呼ばないこと"""

    def write_nothing(job: Any, factory: object) -> None:
        """何も書かない（出力を書かない検索アダプターの代わり）。

        Parameters
        ----------
        job : Any
            使わない。
        factory : object
            使わない。
        """

    monkeypatch.setattr(
        "waha_emulator.studio.nodes.retrieval.run_adapter",
        write_nothing,
    )
    provider = SequenceProvider(answers=["a", "b"])

    with pytest.raises(
        WorkflowError, match=f"^ノード「検索」: {RETRIEVAL_OUTPUT_MISSING_MESSAGE}$"
    ):
        await _workflow(rag_check_flow_data(), provider, FakeSearchClient()).run(
            _request()
        )

    assert provider.received == []


async def test_run_retrieval_with_unreadable_output_names_retrieval_node(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """検索アダプターの出力に contexts がないとき、素の KeyError ではなく、検索ノードの名前つきの失敗になること"""

    def write_broken_output(job: Any, factory: object) -> None:
        """contexts のない出力を書く（検索アダプターの代わり）。

        Parameters
        ----------
        job : Any
            検索アダプターの入力（出力先を持つ）。
        factory : object
            使わない。
        """
        output_dir = next(v for v in job.properties.values() if v.startswith("/"))
        (Path(output_dir) / VIEW_NAME).write_text("{}", encoding="utf-8")

    monkeypatch.setattr(
        "waha_emulator.studio.nodes.retrieval.run_adapter",
        write_broken_output,
    )
    provider = SequenceProvider(answers=["a", "b"])

    with pytest.raises(WorkflowError, match=r"^ノード「検索」: 検索アダプタの出力"):
        await _workflow(rag_check_flow_data(), provider, FakeSearchClient()).run(
            _request()
        )

    assert provider.received == []


async def test_run_traced_says_when_checked_history_is_absent() -> None:
    """会話履歴を渡す設定でも、入力に会話履歴がないときは、そう分かるように記録すること"""
    data = flow_data()
    _node(data, "draft")["config"]["includeHistory"] = True
    provider = SequenceProvider(answers=["a", "b"])

    trace = await _workflow(data, provider).run_traced(_request())

    draft_inputs = {i["label"]: i["value"] for i in trace.steps[1].inputs}
    assert draft_inputs["会話履歴"] == "渡す設定（今回の入力にはなし）"
    assert draft_inputs["添付ファイル"] == "渡していない"


async def test_run_include_question_is_ignored_when_question_passes_through() -> None:
    """検索を素通りしてきた文章が質問そのものなら、「元の質問も渡す」でも二重に送らず、資料があるときの添付は送れないと記録すること"""
    data = rag_check_flow_data()
    _node(data, "answer")["config"].update(includeQuestion=True, includeAttachment=True)
    inputs = {
        SLOT_QUESTION: _slot(QUESTION),
        SLOT_ATTACHMENT: _slot("添付の本文", "memo.txt"),
    }
    provider = SequenceProvider(answers=["回答", "OK"])

    trace = await _workflow(data, provider, FakeSearchClient()).run_traced(
        _request(inputs)
    )

    answer_inputs = {i["label"]: i["value"] for i in trace.steps[2].inputs}
    assert answer_inputs["送った文章"] == QUESTION
    assert answer_inputs["添付ファイル"].startswith("渡していない")
