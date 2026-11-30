"""版 3 のワークフローを動かす実行エンジン。

開始から線をたどり、ノードを 1 つずつ動かす。各ノードは、線でつながった直前のノードの
出力（文章。検索のあとは資料も）を入力にし、自分の出力を次のノードに渡す。
生成AI・検索の呼び出しは、今の `GenerativeAiWorkflow`（アダプターを 1 回動かす）を、
ノードごとに使う。試し実行のために、ノードごとに受け取ったもの・渡したものを記録する。
"""

import asyncio
import json
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from generative_ai_adapter.constants import PropertyIds
from generative_ai_adapter.core_mappers import ChatRuntimeFactory
from generative_ai_core.retrieval.runtime import CoreRetrievalRuntime

from waha_emulator.sessions import (
    SLOT_ATTACHMENT,
    SLOT_HISTORY,
    SLOT_QUESTION,
    SLOT_TEXTDATA,
    SlotFile,
)
from waha_emulator.studio.flow import (
    HANDLE_FALSE,
    HANDLE_TRUE,
    NODE_BRANCH,
    NODE_END,
    NODE_LLM,
    NODE_RETRIEVAL,
    OPERATOR_CONTAINS,
    OPERATOR_EMPTY,
    OPERATOR_EQUALS,
    RAG_OUTPUT_TYPE_VALUE,
    FlowDefinition,
    FlowNode,
)
from waha_emulator.workflow_config import WorkflowDefinition
from waha_emulator.workflows.base import WorkflowError, WorkflowRequest
from waha_emulator.workflows.generative_ai import (
    QUESTION_MISSING_MESSAGE,
    GenerativeAiWorkflow,
)

PROMPT_FILENAME = "question.txt"
TEXT_CONTENT_TYPE = "text/plain"
ANSWER_KEY = "answer"
NOT_UTF8_MESSAGE = "{name} が UTF-8 ではありません"
ANSWER_UNREADABLE_MESSAGE = "生成AIの出力から answer を読めません"
NO_END_MESSAGE = "終了ノードに着く前に、線がなくなりました"
RUN_DIR_PREFIX = "waha-flow-"
CONTEXTS_KEY = "contexts"
CONTENT_KEY = "content"
CONTEXTS_SEPARATOR = "\n\n"
CONTEXTS_UNREADABLE_MESSAGE = "検索の出力（RAG Context JSON）を読めません"
# 生成AI に送る文章の見出し（「元の質問も渡す」のとき、2 つを分けて送る）
QUESTION_HEADING = "【元の質問】"
PREVIOUS_HEADING = "【前のノードの出力】"
PROMPT_SEPARATOR = "\n\n"
# 試し実行で見せる値の長さの上限（画面が長い資料で埋まらないように）
TRACE_VALUE_MAX_LENGTH = 4000
TRACE_TRUNCATED_SUFFIX = "…（以下略）"
NONE_TEXT = "なし"
UNKNOWN_TYPE_TEXT = "種類不明"
PASSED_TEXT = "渡した"
NOT_PASSED_TEXT = "渡していない"
CHECKED_BUT_ABSENT_TEXT = "渡す設定（今回の入力にはなし）"
# 移植元の生成AIアダプタも、RAG Context JSON（資料）を使うときはユーザー列のファイルを使わない
RAG_ATTACHMENT_TEXT = (
    "渡していない（資料を使って答えるときは、アダプターが添付を使わない）"
)
# 受け取った文章をそのまま次に渡すノード
PASS_THROUGH_TYPES = frozenset({NODE_RETRIEVAL, NODE_BRANCH})
OPERATOR_TEXTS: Mapping[str, str] = {
    OPERATOR_CONTAINS: "「{value}」を含む",
    OPERATOR_EQUALS: "「{value}」と等しい",
    OPERATOR_EMPTY: "空",
}


def _decode(slot: SlotFile, name: str) -> str:
    """スロットのファイルを、UTF-8 の文字列にする。

    Parameters
    ----------
    slot : SlotFile
        スロットのファイル。
    name : str
        エラーメッセージに出すスロット名。

    Returns
    -------
    str
        文字列。

    Raises
    ------
    WorkflowError
        UTF-8 でないとき。
    """
    try:
        return slot.data.decode("utf-8")
    except UnicodeDecodeError as e:
        raise WorkflowError(NOT_UTF8_MESSAGE.format(name=name)) from e


def _answer_text(raw: str) -> str:
    """生成AI の出力（回答の JSON）から、回答の文字列を取り出す。

    Parameters
    ----------
    raw : str
        outputfile の中身（出力モード 0・1 の JSON）。

    Returns
    -------
    str
        回答の文字列。

    Raises
    ------
    WorkflowError
        JSON から `answer` を読めないとき。
    """
    try:
        answer = json.loads(raw)[ANSWER_KEY]
    except (ValueError, KeyError, TypeError) as e:
        raise WorkflowError(ANSWER_UNREADABLE_MESSAGE) from e
    if not isinstance(answer, str):
        raise WorkflowError(ANSWER_UNREADABLE_MESSAGE)
    return answer


def answer_json(answer: str) -> str:
    """回答の文字列から、チャットの回答の JSON（outputfile の形）を作る。

    Parameters
    ----------
    answer : str
        回答の文字列。

    Returns
    -------
    str
        `answer`・`filepaths`・`references`・`imageExplanations` を持つ JSON。
    """
    return json.dumps(
        {
            "answer": answer,
            "filepaths": [],
            "references": [],
            "imageExplanations": [],
        },
        ensure_ascii=False,
    )


def compose_prompt(instruction: str, text: str, question: str | None) -> str:
    """生成AI に送る文章を組み立てる（指示 ＋ 前から来た文章）。

    Parameters
    ----------
    instruction : str
        利用者が書いた指示（空でもよい）。
    text : str
        前から来た文章。
    question : str | None
        元の質問も渡すときは、その質問。渡さないときは None。

    Returns
    -------
    str
        送る文章。指示が空で質問も渡さないときは、前から来た文章そのもの。
    """
    parts: list[str] = []
    if instruction.strip():
        parts.append(instruction.strip())
    if question is None:
        parts.append(text)
    else:
        parts.append(f"{QUESTION_HEADING}\n{question}")
        parts.append(f"{PREVIOUS_HEADING}\n{text}")
    return PROMPT_SEPARATOR.join(parts)


def _evaluate(operator: str, actual: str, expected: str) -> bool:
    """条件分岐の条件を調べる（大文字小文字は区別しない）。

    Parameters
    ----------
    operator : str
        演算子（`contains`・`equals`・`empty`）。
    actual : str
        調べる文章。
    expected : str
        比べる値（`empty` では使わない。前後の空白は無視する）。

    Returns
    -------
    bool
        条件に合えば True（「はい」）。

    Raises
    ------
    WorkflowError
        未対応の演算子のとき（検証済みの定義では起きない）。
    """
    if operator == OPERATOR_EMPTY:
        return not actual.strip()
    if operator == OPERATOR_CONTAINS:
        return expected.strip().lower() in actual.lower()
    if operator == OPERATOR_EQUALS:
        return actual.strip().lower() == expected.strip().lower()
    raise WorkflowError(f"未対応の演算子です: {operator}")


def _contexts_text(path: Path) -> tuple[str, int]:
    """RAG Context JSON の、引用資料の本文を 1 つの文字列にまとめる。

    Parameters
    ----------
    path : Path
        検索ノードが書いた RAG Context JSON。

    Returns
    -------
    tuple[str, int]
        各引用資料の本文（`content`）を空行で区切ってつないだものと、資料の件数。

    Raises
    ------
    WorkflowError
        読めない・形が違うとき。
    """
    try:
        contexts = json.loads(path.read_text(encoding="utf-8"))[CONTEXTS_KEY]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise WorkflowError(CONTEXTS_UNREADABLE_MESSAGE) from e
    if not isinstance(contexts, list):
        raise WorkflowError(CONTEXTS_UNREADABLE_MESSAGE)
    items = [c for c in contexts if isinstance(c, dict)]
    text = CONTEXTS_SEPARATOR.join(str(c.get(CONTENT_KEY, "")) for c in items)
    return text, len(items)


def _shorten(value: str) -> str:
    """試し実行で見せる値を、上限の長さに切る。

    Parameters
    ----------
    value : str
        値。

    Returns
    -------
    str
        上限を超えた分を省いた値。
    """
    if len(value) <= TRACE_VALUE_MAX_LENGTH:
        return value
    return value[:TRACE_VALUE_MAX_LENGTH] + TRACE_TRUNCATED_SUFFIX


def _item(label: str, value: str) -> dict[str, str]:
    """試し実行で見せる 1 つの値（名前と中身）を作る。

    Parameters
    ----------
    label : str
        名前。
    value : str
        中身。

    Returns
    -------
    dict[str, str]
        `label`・`value`。
    """
    return {"label": label, "value": _shorten(value)}


def _passed_text(checked: bool, request: WorkflowRequest, slot_name: str) -> str:
    """試し実行で見せる、会話履歴・添付ファイルを生成AI に渡したかの説明。

    Parameters
    ----------
    checked : bool
        「渡す」にチェックしているか。
    request : WorkflowRequest
        ワークフローへの入力。
    slot_name : str
        スロット名。

    Returns
    -------
    str
        渡した／渡す設定だが入力になかった／渡していない。
    """
    if not checked:
        return NOT_PASSED_TEXT
    return PASSED_TEXT if slot_name in request.inputs else CHECKED_BUT_ABSENT_TEXT


@dataclass(frozen=True)
class NodeOutput:
    """ノードが次に渡すもの。

    Attributes
    ----------
    text : str
        文章（開始は質問、生成AI は答え。検索・条件分岐は受け取った文章をそのまま）。
    raw : str | None
        文章が生成AI の答えのとき、その回答の JSON（引用元つき）。終了がそのまま返す。
    contexts : Path | None
        上流の検索が書いた資料（RAG Context JSON）。あとの生成AI が引用して答える。
    contexts_count : int
        資料の件数。
    """

    text: str
    raw: str | None = None
    contexts: Path | None = None
    contexts_count: int = 0


@dataclass
class TraceStep:
    """試し実行で見せる、1 つのノードの記録。

    Attributes
    ----------
    node : FlowNode
        ノード。
    inputs : list[dict[str, str]]
        受け取ったもの（名前と中身）。
    outputs : list[dict[str, str]]
        渡したもの（名前と中身）。
    error : str | None
        失敗したときの理由。
    """

    node: FlowNode
    inputs: list[dict[str, str]] = field(default_factory=list)
    outputs: list[dict[str, str]] = field(default_factory=list)
    error: str | None = None

    def to_json(self) -> dict[str, Any]:
        """画面に返す形にする。

        Returns
        -------
        dict[str, Any]
            `nodeId`・`name`・`type`・`inputs`・`outputs`（失敗したら `error` も）。
        """
        data: dict[str, Any] = {
            "nodeId": self.node.id,
            "name": self.node.name,
            "type": self.node.type,
            "inputs": self.inputs,
            "outputs": self.outputs,
        }
        if self.error is not None:
            data["error"] = self.error
        return data


@dataclass(frozen=True)
class RunTrace:
    """試し実行の結果。

    Attributes
    ----------
    output : str | None
        outputfile の中身。失敗したときは None。
    error : str | None
        失敗の理由（ノードの名前つき）。成功したときは None。
    steps : list[TraceStep]
        動いたノードの記録（動いた順）。
    """

    output: str | None
    error: str | None
    steps: list[TraceStep]


@dataclass
class _RunState:
    """1 回の実行の途中の状態。

    Attributes
    ----------
    run_dir : Path
        この実行の作業ディレクトリ（検索の出力を置く。実行が終わると消える）。
    question : str
        元の質問。
    outputs : dict[str, NodeOutput]
        動いたノードの ID → 次に渡したもの。
    steps : list[TraceStep]
        試し実行の記録。
    """

    run_dir: Path
    question: str
    outputs: dict[str, NodeOutput] = field(default_factory=dict)
    steps: list[TraceStep] = field(default_factory=list)


class FlowWorkflow:
    """版 3 のワークフロー（開始から終了まで、ノードを順に動かす）。"""

    def __init__(
        self,
        flow: FlowDefinition,
        plans: Mapping[str, WorkflowDefinition],
        chat_runtime_factory: ChatRuntimeFactory | None = None,
        retrieval_runtime_factory: Callable[[], CoreRetrievalRuntime] | None = None,
    ) -> None:
        """定義を受け取る。

        Parameters
        ----------
        flow : FlowDefinition
            ワークフローの定義。
        plans : Mapping[str, WorkflowDefinition]
            生成AI・検索ノードの ID → アダプターを動かす定義（`compile_flow` の結果）。
        chat_runtime_factory : ChatRuntimeFactory | None
            core の chat を作る処理（テストでプロバイダを差し替える）。
        retrieval_runtime_factory : Callable[[], CoreRetrievalRuntime] | None
            core の検索を作る処理（テストで差し替える）。
        """
        self.flow = flow
        self._plans = plans
        self._chat_runtime_factory = chat_runtime_factory
        self._retrieval_runtime_factory = retrieval_runtime_factory

    async def run(self, request: WorkflowRequest) -> str:
        """開始から終了まで動かし、outputfile の中身を返す（server-local から呼ばれる経路）。

        Parameters
        ----------
        request : WorkflowRequest
            入力。

        Returns
        -------
        str
            outputfile の中身。

        Raises
        ------
        WorkflowError
            入力が不正・ノードが失敗したとき（ノードの失敗は、頭にノードの名前を付ける）。
        """
        trace = await self.run_traced(request)
        if trace.output is None:
            raise WorkflowError(trace.error or NO_END_MESSAGE)
        return trace.output

    async def run_traced(self, request: WorkflowRequest) -> RunTrace:
        """開始から終了まで動かし、出力と、ノードごとの入出力の記録を返す（試し実行）。

        Parameters
        ----------
        request : WorkflowRequest
            入力。

        Returns
        -------
        RunTrace
            出力（失敗したら理由）と、動いたノードの記録。
        """
        with tempfile.TemporaryDirectory(prefix=RUN_DIR_PREFIX) as directory:
            start = self.flow.start()
            try:
                question = self._question(request)
            except WorkflowError as e:
                return RunTrace(None, str(e), [TraceStep(start, error=str(e))])
            state = _RunState(Path(directory), question)
            self._run_start(start, request, state)
            previous = start.id
            current = self.flow.next_id(start.id)
            # 定義は、輪がなく、すべての道が終了に着くことを、保存の時点で確かめてある
            while current is not None:
                node = self.flow.node(current)
                step = TraceStep(node)
                state.steps.append(step)
                try:
                    if node.type == NODE_END:
                        output = self._finish(node, state, previous, step)
                        return RunTrace(output, None, state.steps)
                    handle = await self._run_node(node, request, state, previous, step)
                except WorkflowError as e:
                    message = f"ノード「{node.name}」: {e}"
                    step.error = str(e)
                    return RunTrace(None, message, state.steps)
                previous = node.id
                current = self.flow.next_id(node.id, handle)
        # 終了ノードに着かずに、線が尽きた（検証済みの定義では起きない）
        return RunTrace(None, NO_END_MESSAGE, state.steps)

    @staticmethod
    def _question(request: WorkflowRequest) -> str:
        """入力から質問を取り出す。

        Parameters
        ----------
        request : WorkflowRequest
            入力。

        Returns
        -------
        str
            質問。

        Raises
        ------
        WorkflowError
            質問がない・UTF-8 でないとき。
        """
        question = request.inputs.get(SLOT_QUESTION)
        if question is None:
            raise WorkflowError(QUESTION_MISSING_MESSAGE)
        return _decode(question, SLOT_QUESTION)

    def _run_start(
        self, node: FlowNode, request: WorkflowRequest, state: _RunState
    ) -> None:
        """開始ノードの出力（質問）を置き、受け取った 4 つを記録する。

        Parameters
        ----------
        node : FlowNode
            開始ノード。
        request : WorkflowRequest
            入力。
        state : _RunState
            1 回の実行の途中の状態。
        """
        state.outputs[node.id] = NodeOutput(state.question)
        state.steps.append(
            TraceStep(
                node,
                outputs=[
                    _item("質問（次のノードへ）", state.question),
                    _item("添付ファイル", self._attachment_text(request)),
                    _item("会話履歴", self._slot_text(request, SLOT_HISTORY)),
                    _item("textData", self._slot_text(request, SLOT_TEXTDATA)),
                ],
            )
        )

    @staticmethod
    def _attachment_text(request: WorkflowRequest) -> str:
        """試し実行で見せる、添付ファイルの説明。

        Parameters
        ----------
        request : WorkflowRequest
            入力。

        Returns
        -------
        str
            ファイル名・種類・大きさ。なければ「なし」。
        """
        attachment = request.inputs.get(SLOT_ATTACHMENT)
        if attachment is None:
            return NONE_TEXT
        return (
            f"{attachment.filename}（{attachment.content_type or UNKNOWN_TYPE_TEXT}、"
            f"{len(attachment.data)} バイト）"
        )

    @staticmethod
    def _slot_text(request: WorkflowRequest, slot_name: str) -> str:
        """試し実行で見せる、文字のスロット（会話履歴・textData）の中身。

        Parameters
        ----------
        request : WorkflowRequest
            入力。
        slot_name : str
            スロット名。

        Returns
        -------
        str
            中身（UTF-8 でなければ大きさ）。なければ「なし」。
        """
        slot = request.inputs.get(slot_name)
        if slot is None:
            return NONE_TEXT
        try:
            return slot.data.decode("utf-8")
        except UnicodeDecodeError:
            return f"（{len(slot.data)} バイト）"

    @staticmethod
    def _input_of(node: FlowNode, state: _RunState, previous: str) -> NodeOutput:
        """ノードが入力にするもの（直前のノード、または `config.source` のノードの出力）。

        資料は、`source` を選んだときも、線でつながった直前のノードから引き継ぐ。

        Parameters
        ----------
        node : FlowNode
            ノード。
        state : _RunState
            1 回の実行の途中の状態。
        previous : str
            線でつながった直前のノードの ID。

        Returns
        -------
        NodeOutput
            入力。
        """
        line = state.outputs[previous]
        source_id = node.config.get("source")
        if source_id is None:
            return line
        chosen = state.outputs[source_id]
        return replace(
            chosen, contexts=line.contexts, contexts_count=line.contexts_count
        )

    async def _run_node(
        self,
        node: FlowNode,
        request: WorkflowRequest,
        state: _RunState,
        previous: str,
        step: TraceStep,
    ) -> str | None:
        """終了以外のノードを 1 つ動かし、次に渡すものを置く。

        Parameters
        ----------
        node : FlowNode
            動かすノード。
        request : WorkflowRequest
            ワークフローへの入力。
        state : _RunState
            1 回の実行の途中の状態。
        previous : str
            線でつながった直前のノードの ID。
        step : TraceStep
            試し実行の記録（ここに入出力を書く）。

        Returns
        -------
        str | None
            条件分岐では、たどる線の出口（`true`・`false`）。それ以外は None。

        Raises
        ------
        WorkflowError
            ノードが失敗したとき・動かせない種類のとき。
        """
        given = self._input_of(node, state, previous)
        if node.type == NODE_RETRIEVAL:
            state.outputs[node.id] = await self._run_retrieval(
                node, request, state, given, step
            )
            return None
        if node.type == NODE_LLM:
            state.outputs[node.id] = await self._run_llm(
                node, request, state, given, step
            )
            return None
        if node.type == NODE_BRANCH:
            operator, value = node.config["operator"], node.config["value"]
            matched = _evaluate(operator, given.text, value)
            step.inputs = [
                _item("調べた文章", given.text),
                _item("条件", OPERATOR_TEXTS[operator].format(value=value)),
            ]
            step.outputs = [
                _item("結果", "はい" if matched else "いいえ"),
                _item("次に渡した文章", given.text),
            ]
            state.outputs[node.id] = given
            return HANDLE_TRUE if matched else HANDLE_FALSE
        # 検証済みの定義では、ここには来ない
        raise WorkflowError(f"動かせないノードの種類です: {node.type}")

    async def _run_retrieval(
        self,
        node: FlowNode,
        request: WorkflowRequest,
        state: _RunState,
        given: NodeOutput,
        step: TraceStep,
    ) -> NodeOutput:
        """検索ノードを動かし、受け取った文章に資料を付けて渡す。

        Parameters
        ----------
        node : FlowNode
            検索ノード。
        request : WorkflowRequest
            ワークフローへの入力。
        state : _RunState
            1 回の実行の途中の状態。
        given : NodeOutput
            受け取ったもの。
        step : TraceStep
            試し実行の記録。

        Returns
        -------
        NodeOutput
            受け取った文章と、見つけた資料。

        Raises
        ------
        WorkflowError
            検索アダプターが失敗した・出力を読めないとき。
        """
        step.inputs = [_item("検索した文章", given.text)]
        node_dir = state.run_dir / node.id
        node_dir.mkdir()
        workflow = GenerativeAiWorkflow(
            self._plans[node.id],
            self._chat_runtime_factory,
            self._retrieval_runtime_factory,
        )
        path = await asyncio.to_thread(
            workflow.retrieve_into, request, given.text, node_dir
        )
        text, count = _contexts_text(path)
        step.outputs = [
            _item(f"資料（{count} 件）", text or NONE_TEXT),
            _item("次に渡した文章", given.text),
        ]
        return replace(given, contexts=path, contexts_count=count)

    async def _run_llm(
        self,
        node: FlowNode,
        request: WorkflowRequest,
        state: _RunState,
        given: NodeOutput,
        step: TraceStep,
    ) -> NodeOutput:
        """生成AI ノードを動かし、答えを渡す。

        前に検索があれば、その資料を引用資料にして、RAG（出力モード 1）で答えさせる。

        Parameters
        ----------
        node : FlowNode
            生成AI ノード。
        request : WorkflowRequest
            ワークフローへの入力。
        state : _RunState
            1 回の実行の途中の状態。
        given : NodeOutput
            受け取ったもの。
        step : TraceStep
            試し実行の記録。

        Returns
        -------
        NodeOutput
            答えと、その回答の JSON（資料は引き継ぐ）。

        Raises
        ------
        WorkflowError
            生成AI が失敗したとき・出力から回答を読めないとき。
        """
        config = node.config
        # 受け取った文章が質問そのもの（開始から検索・条件分岐を素通りしてきた）なら、
        # 「元の質問も渡す」でも二重に送らない
        from_start = self._text_origin(node) == self.flow.start().id
        question = (
            state.question if config["includeQuestion"] and not from_start else None
        )
        prompt = compose_prompt(config["instruction"], given.text, question)
        definition = self._plans[node.id]
        if given.contexts is not None:
            definition = replace(
                definition,
                output_type=RAG_OUTPUT_TYPE_VALUE,
                rag_context_json=str(given.contexts),
                properties={
                    **definition.properties,
                    PropertyIds.RAG_CONTEXT_JSON_ALLOW_ROOT: str(given.contexts.parent),
                },
            )
        inputs = self._inputs_for(request, prompt, config)
        step.inputs = [
            _item("送った文章", prompt),
            _item(
                "資料",
                f"{given.contexts_count} 件（引用して答える）"
                if given.contexts is not None
                else NONE_TEXT,
            ),
            _item(
                "会話履歴",
                _passed_text(config["includeHistory"], request, SLOT_HISTORY),
            ),
            _item(
                "添付ファイル",
                # RAG（資料あり）では、アダプターが添付ファイルを受け取らない
                RAG_ATTACHMENT_TEXT
                if config["includeAttachment"] and given.contexts is not None
                else _passed_text(
                    config["includeAttachment"], request, SLOT_ATTACHMENT
                ),
            ),
        ]
        workflow = GenerativeAiWorkflow(
            definition, self._chat_runtime_factory, self._retrieval_runtime_factory
        )
        raw = await workflow.run(replace(request, inputs=inputs))
        answer = _answer_text(raw)
        step.outputs = [_item("答え", answer)]
        return replace(given, text=answer, raw=raw)

    def _text_origin(self, node: FlowNode) -> str | None:
        """ノードが受け取る文章を作ったノード（開始か生成AI）の ID を返す。

        検索・条件分岐は受け取った文章をそのまま渡すため、さかのぼる。

        Parameters
        ----------
        node : FlowNode
            ノード。

        Returns
        -------
        str | None
            文章を作ったノードの ID。
        """
        origin = node.config.get("source") or self._line_source(node)
        while origin is not None:
            current = self.flow.node(origin)
            if current.type not in PASS_THROUGH_TYPES:
                return origin
            origin = current.config.get("source") or self._line_source(current)
        return None

    def _line_source(self, node: FlowNode) -> str | None:
        """線でつながった直前のノードの ID を返す。

        Parameters
        ----------
        node : FlowNode
            ノード。

        Returns
        -------
        str | None
            直前のノードの ID（開始ノードは None）。
        """
        return next((e.source for e in self.flow.edges if e.target == node.id), None)

    @staticmethod
    def _inputs_for(
        request: WorkflowRequest, prompt: str, config: Mapping[str, Any]
    ) -> dict[str, SlotFile]:
        """生成AI ノードに渡す入力スロットを作る。

        質問は、組み立てた文章に差し替える。会話履歴・添付ファイルは、チェックしたときだけ
        渡す（textData は、保存先の検証・ストリームの指定を失わないよう、いつも渡す）。

        Parameters
        ----------
        request : WorkflowRequest
            ワークフローへの入力。
        prompt : str
            送る文章。
        config : Mapping[str, Any]
            生成AI ノードの設定。

        Returns
        -------
        dict[str, SlotFile]
            入力スロット。
        """
        inputs = dict(request.inputs)
        inputs[SLOT_QUESTION] = SlotFile(
            PROMPT_FILENAME, TEXT_CONTENT_TYPE, prompt.encode("utf-8")
        )
        if not config["includeHistory"]:
            inputs.pop(SLOT_HISTORY, None)
        if not config["includeAttachment"]:
            inputs.pop(SLOT_ATTACHMENT, None)
        return inputs

    def _finish(
        self, node: FlowNode, state: _RunState, previous: str, step: TraceStep
    ) -> str:
        """終了ノードの出力（server-local に返す回答の JSON）を作る。

        決まった文があれば、それを回答にする。受け取った文章が生成AI の答えなら、
        その回答の JSON（引用元つき）をそのまま返す。それ以外は、文章を回答の JSON にする。

        Parameters
        ----------
        node : FlowNode
            終了ノード。
        state : _RunState
            1 回の実行の途中の状態。
        previous : str
            線でつながった直前のノードの ID。
        step : TraceStep
            試し実行の記録。

        Returns
        -------
        str
            outputfile の中身。
        """
        fixed = node.config.get("fixedText")
        if fixed is not None:
            step.inputs = [_item("決まった文", fixed)]
            output = answer_json(fixed)
        else:
            given = self._input_of(node, state, previous)
            step.inputs = [_item("回答にした文章", given.text)]
            output = given.raw if given.raw is not None else answer_json(given.text)
        step.outputs = [_item("回答（server-local に返す JSON）", output)]
        return output
