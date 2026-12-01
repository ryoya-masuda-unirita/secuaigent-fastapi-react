"""生成AI ノード（`llm`）。生成AIアダプタ（generative-ai-adapter の App）を 1 回動かす。

前から来た文章と「指示」を合わせて生成AI に送り、答えを次に渡す。上流に検索があれば、
その資料（RAG Context JSON）を引用資料にして RAG（出力モード 1）で答えさせる。
本物の Waha! のジョブと同じく、入力スロットをアダプタの列・プロパティに割り当てる。

| 入力 | アダプタへの渡し方 |
|---|---|
| 送る文章 | index 0（ユーザー・文字） |
| `attachmentfile` | index 0（ユーザー・FILE）。「添付ファイルを渡す」で、資料がないときだけ |
| `history` | index 4（会話履歴Json・FILE）。「会話履歴を渡す」のときだけ |
| `textdata` | プロパティ 43（SecuAiGent textData JSON file path）。いつも渡す |
| execute の `streamfilepath` | プロパティ 42（推論出力先ファイルパス） |
| 上流の検索の資料 | index 6（RAG Context JSONパス・FILE）。資料があるときだけ |

アダプタは同期処理（移植元と同じ）のため、別スレッドで動かす。
"""

import asyncio
import json
import logging
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path, PurePath
from typing import TYPE_CHECKING, Any

from generative_ai_adapter.app import App
from generative_ai_adapter.constants import PropertyIds
from generative_ai_adapter.core_mappers import ChatRuntimeFactory
from generative_ai_adapter.vendor import VENDOR_MAP
from generative_ai_adapter.waha import (
    SKIPPED_FILE_PATH,
    ColumnData,
    ColumnInformation,
    ColumnType,
)

from waha_emulator.servicerun.jobs import STREAM_FILE_PARAM
from waha_emulator.servicerun.sessions import (
    SLOT_ATTACHMENT,
    SLOT_HISTORY,
    SLOT_QUESTION,
    SlotFile,
)
from waha_emulator.servicerun.stream_file import resolve_allowed
from waha_emulator.workflows.context import (
    NONE_TEXT,
    NodeContext,
    NodeResult,
    NodeSpec,
    PortSpec,
    WorkflowError,
    WorkflowRequest,
    item,
    write_text_data,
)
from waha_emulator.workflows.properties import GENERATIVE_AI, parse_properties
from waha_emulator.workflows.validation import GraphError

if TYPE_CHECKING:
    # flow.py がノードの一覧を読むため、実行時には読まない（循環を避ける）
    from waha_emulator.workflows.flow import FlowNode

logger = logging.getLogger(__name__)

TYPE = "llm"
FLAGS = ("includeQuestion", "includeHistory", "includeAttachment")
CONFIG_KEYS = frozenset({"instruction", "properties", "source", *FLAGS})
MAX_INSTRUCTION_LENGTH = 20000
NORMAL_CHAT_OUTPUT_TYPE = 0
RAG_OUTPUT_TYPE = 1
OUTPUT_VIEW_NAME = "output.json"
HISTORY_FILENAME = "histories.json"
ATTACHMENT_DIRNAME = "attachments"
ATTACHMENT_FALLBACK_FILENAME = "attachment"
JOB_DIR_PREFIX = "waha-job-"
PROMPT_FILENAME = "question.txt"
TEXT_CONTENT_TYPE = "text/plain"
INDEX_USER = 0
INDEX_HISTORY = 4
INDEX_RAG_JSON = 6
ANSWER_KEY = "answer"
ANSWER_UNREADABLE_MESSAGE = "生成AIの出力から answer を読めません"
OUTPUT_MISSING_MESSAGE = "生成AIアダプタが出力ファイルを書きませんでした"
ADAPTER_FAILED_PREFIX = "生成AIアダプタの実行に失敗しました"
# 生成AI に送る文章の見出し（「元の質問も渡す」のとき、2 つを分けて送る）
QUESTION_HEADING = "【元の質問】"
PREVIOUS_HEADING = "【前のノードの出力】"
PROMPT_SEPARATOR = "\n\n"
PASSED_TEXT = "渡した"
NOT_PASSED_TEXT = "渡していない"
CHECKED_BUT_ABSENT_TEXT = "渡す設定（今回の入力にはなし）"
# 移植元の生成AIアダプタも、RAG Context JSON（資料）を使うときはユーザー列のファイルを使わない
RAG_ATTACHMENT_TEXT = (
    "渡していない（資料を使って答えるときは、アダプターが添付を使わない）"
)
# 受け取った文章をそのまま次に渡すノード（「元の質問も渡す」の判定で、さかのぼる）
PASS_THROUGH_TYPES = frozenset({"retrieval", "branch"})


@dataclass(frozen=True)
class LlmPlan:
    """生成AI ノードでアダプタを動かす定義。

    Attributes
    ----------
    properties : Mapping[int, str]
        生成AIアダプタのプロパティ（ID → 値。`${…}` は展開済み）。
    """

    properties: Mapping[int, str]

    def describe(self) -> str:
        """ログに出す要約（API キーなどの値は出さない）。

        Returns
        -------
        str
            ベンダーとモデル名。
        """
        vendor = self.properties.get(PropertyIds.VENDOR, "")
        model = self.properties.get(PropertyIds.MODEL_NAME, "")
        return f"vendor={VENDOR_MAP.get(vendor, vendor)}, model={model}"


def parse_config(raw: dict[str, Any], where: str) -> dict[str, Any]:
    """生成AI ノードの設定（指示・接続・渡すもののチェック）を検証する。

    Parameters
    ----------
    raw : dict[str, Any]
        JSON の `config`。
    where : str
        エラーメッセージに出す場所。

    Returns
    -------
    dict[str, Any]
        `instruction`・`properties`・`includeQuestion`・`includeHistory`・
        `includeAttachment`。

    Raises
    ------
    GraphError
        設定が不正なとき。
    """
    instruction = raw.get("instruction", "")
    if not isinstance(instruction, str) or len(instruction) > MAX_INSTRUCTION_LENGTH:
        raise GraphError(
            f"{where}: config.instruction は {MAX_INSTRUCTION_LENGTH} 文字までの"
            "文字列にしてください"
        )
    properties = raw.get("properties", {})
    if not isinstance(properties, dict):
        raise GraphError(f"{where}: config.properties はオブジェクトにしてください")
    config: dict[str, Any] = {"instruction": instruction, "properties": properties}
    for flag in FLAGS:
        value = raw.get(flag, False)
        if not isinstance(value, bool):
            raise GraphError(f"{where}: config.{flag} は真偽値にしてください")
        config[flag] = value
    return config


def compile_plan(node: "FlowNode", environ: Mapping[str, str]) -> LlmPlan:
    """接続のプロパティを検証し、生成AIアダプタを動かす定義にする。

    Parameters
    ----------
    node : FlowNode
        生成AI ノード（`{name}` は置き換え済み）。
    environ : Mapping[str, str]
        環境変数。

    Returns
    -------
    LlmPlan
        アダプタを動かす定義。

    Raises
    ------
    GraphError
        接続が不正なとき。
    """
    return LlmPlan(
        parse_properties(
            node.config["properties"], environ, f"ノード「{node.id}」", GENERATIVE_AI
        )
    )


def answer_text(raw: str) -> str:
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


def _safe_filename(filename: str) -> str:
    """アップロードされたファイル名から、ジョブのディレクトリに置く名前を作る。

    Parameters
    ----------
    filename : str
        アップロード時のファイル名。

    Returns
    -------
    str
        ディレクトリの区切りを含まない名前。
    """
    name = PurePath(filename.replace("\\", "/")).name
    return name if name not in ("", ".", "..") else ATTACHMENT_FALLBACK_FILENAME


@cache
def _names_by_id() -> dict[int, str]:
    """プロパティ ID → 名前の対応（ログ用。一度だけ作る）。

    Returns
    -------
    dict[int, str]
        ID → 名前。
    """
    return {value: name for name, value in PropertyIds.by_name().items()}


def _property_names(properties: Mapping[int, str]) -> list[str]:
    """ログに出すプロパティの名前の一覧（値は出さない）。

    Parameters
    ----------
    properties : Mapping[int, str]
        プロパティ。

    Returns
    -------
    list[str]
        名前の一覧。
    """
    names = _names_by_id()
    return sorted(names.get(prop_id, str(prop_id)) for prop_id in properties)


@dataclass(frozen=True)
class AdapterJob:
    """生成AIアダプタに渡す 1 回分の列とプロパティ。

    Attributes
    ----------
    columns : list[ColumnInformation]
        列の定義。
    record : list[ColumnData]
        列の値。
    properties : dict[int, str]
        プロパティ（ID → 値）。
    output_type : int
        出力モード（0: 回答の JSON、1: 資料を引用した回答の JSON）。
    """

    columns: list[ColumnInformation]
    record: list[ColumnData]
    properties: dict[int, str]
    output_type: int


def build_adapter_job(
    plan: LlmPlan,
    request: WorkflowRequest,
    job_dir: Path,
    contexts: Path | None = None,
) -> AdapterJob:
    """入力スロットをジョブのディレクトリに置き、アダプタの列・プロパティにする。

    Parameters
    ----------
    plan : LlmPlan
        アダプタを動かす定義。
    request : WorkflowRequest
        アダプタへの入力（`question` は送る文章に差し替え済み）。
    job_dir : Path
        ジョブのディレクトリ（アダプタの出力先も兼ねる）。
    contexts : Path | None
        上流の検索が書いた資料（RAG Context JSON）。あれば RAG（出力モード 1）で動かす。

    Returns
    -------
    AdapterJob
        列とプロパティ。

    Raises
    ------
    WorkflowError
        送る文章がない・UTF-8 でない、textData の streamfilepath が許可の外のとき。
    """
    inputs = request.inputs
    question_slot = inputs.get(SLOT_QUESTION)
    if question_slot is None:
        raise WorkflowError("生成AI に送る文章がありません")
    try:
        question = question_slot.data.decode("utf-8")
    except UnicodeDecodeError as e:
        raise WorkflowError(f"{SLOT_QUESTION} が UTF-8 ではありません") from e

    output_type = NORMAL_CHAT_OUTPUT_TYPE if contexts is None else RAG_OUTPUT_TYPE
    properties = dict(plan.properties)
    properties[PropertyIds.OUTPUT_DIR] = str(job_dir)
    stream_path = request.params.get(STREAM_FILE_PARAM)
    if stream_path:
        # 確かめた後にシンボリックリンクへ差し替えられても辿らないよう、解決後のパスを渡す
        properties[PropertyIds.REASONING_OUTPUT_PATH] = str(
            resolve_allowed(stream_path, request.stream_allowed_dir)
        )
    text_data_path = write_text_data(request, job_dir)
    if text_data_path is not None:
        properties[PropertyIds.TEXT_DATA_JSON_FILE_PATH] = str(text_data_path)

    columns = [ColumnInformation("ユーザー", ColumnType.CHAR, INDEX_USER)]
    record = [ColumnData.char(question)]
    if contexts is None:
        attachment = inputs.get(SLOT_ATTACHMENT)
        attachment_path = SKIPPED_FILE_PATH
        if attachment is not None:
            # 固定名のファイル（textData.json・histories.json・output.json）と同じ名前の
            # 添付で上書きされないよう、専用のサブディレクトリに置く
            attachment_dir = job_dir / ATTACHMENT_DIRNAME
            attachment_dir.mkdir()
            path = attachment_dir / _safe_filename(attachment.filename)
            path.write_bytes(attachment.data)
            attachment_path = str(path)
        columns.append(ColumnInformation("添付", ColumnType.FILE, INDEX_USER))
        record.append(ColumnData.file(attachment_path))
    history = inputs.get(SLOT_HISTORY)
    history_path = SKIPPED_FILE_PATH
    if history is not None:
        path = job_dir / HISTORY_FILENAME
        path.write_bytes(history.data)
        history_path = str(path)
    columns.append(ColumnInformation("会話履歴Json", ColumnType.FILE, INDEX_HISTORY))
    record.append(ColumnData.file(history_path))
    if contexts is not None:
        # 上流の検索が書いた RAG Context JSON だけを読ませる
        properties[PropertyIds.RAG_CONTEXT_JSON_ALLOW_ROOT] = str(contexts.parent)
        columns.append(
            ColumnInformation("RAG Context JSONパス", ColumnType.FILE, INDEX_RAG_JSON)
        )
        record.append(ColumnData.file(str(contexts)))
    return AdapterJob(columns, record, properties, output_type)


def run_adapter(
    job: AdapterJob, chat_runtime_factory: ChatRuntimeFactory | None
) -> None:
    """Waha! と同じ順序でアダプタを呼ぶ。

    set_property → connect → set_column_information → set_view_name →
    before_execute → write。

    Parameters
    ----------
    job : AdapterJob
        列とプロパティ。
    chat_runtime_factory : ChatRuntimeFactory | None
        core の chat を作る処理（テストでプロバイダを差し替える）。
    """
    app = App(chat_runtime_factory)
    for prop_id, value in job.properties.items():
        app.set_property(prop_id, value)
    app.connect(job.output_type)
    for column in job.columns:
        app.validate_column_information(column)
    app.set_column_information(job.columns)
    app.set_view_name(OUTPUT_VIEW_NAME)
    app.before_execute()
    app.write(job.record)


def generate(
    plan: LlmPlan,
    request: WorkflowRequest,
    contexts: Path | None,
    chat_runtime_factory: ChatRuntimeFactory | None,
) -> str:
    """ジョブのディレクトリを作って生成AIアダプタを動かし、出力ファイルの中身を返す。

    Parameters
    ----------
    plan : LlmPlan
        アダプタを動かす定義。
    request : WorkflowRequest
        アダプタへの入力。
    contexts : Path | None
        上流の検索が書いた資料。
    chat_runtime_factory : ChatRuntimeFactory | None
        core の chat を作る処理。

    Returns
    -------
    str
        出力ファイル（回答の JSON）の中身。

    Raises
    ------
    WorkflowError
        入力が不正・アダプタが失敗した・出力がないとき。
    """
    with tempfile.TemporaryDirectory(prefix=JOB_DIR_PREFIX) as directory:
        job_dir = Path(directory)
        job = build_adapter_job(plan, request, job_dir, contexts)
        logger.info(
            "node llm: serviceId=%s, %s, outputType=%d, columns=%s, properties=%s",
            request.service_id,
            plan.describe(),
            job.output_type,
            [(c.index, c.col_type.name) for c in job.columns],
            _property_names(job.properties),
        )
        try:
            run_adapter(job, chat_runtime_factory)
        except Exception as e:
            logger.warning(
                "generative-ai adapter failed: serviceId=%s, error=%s",
                request.service_id,
                type(e).__name__,
            )
            raise WorkflowError(f"{ADAPTER_FAILED_PREFIX}: {e}") from e
        output = job_dir / OUTPUT_VIEW_NAME
        if not output.exists():
            raise WorkflowError(OUTPUT_MISSING_MESSAGE)
        return output.read_text(encoding="utf-8")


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


def _inputs_for(
    request: WorkflowRequest, prompt: str, config: Mapping[str, Any]
) -> dict[str, SlotFile]:
    """生成AI に渡す入力スロットを作る。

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


def _text_origin(ctx: NodeContext) -> str | None:
    """ノードが受け取る文章を作ったノード（開始か生成AI）の ID を返す。

    検索・条件分岐は受け取った文章をそのまま渡すため、さかのぼる。

    Parameters
    ----------
    ctx : NodeContext
        ノードを動かすときに渡すもの。

    Returns
    -------
    str | None
        文章を作ったノードの ID。
    """
    flow = ctx.flow
    origin = ctx.node.config.get("source") or flow.previous_id(ctx.node.id)
    while origin is not None:
        current = flow.node(origin)
        if current.type not in PASS_THROUGH_TYPES:
            return origin
        origin = current.config.get("source") or flow.previous_id(current.id)
    return None


async def run(ctx: NodeContext) -> NodeResult:
    """生成AI ノードを動かし、答えを渡す。

    前に検索があれば、その資料を引用資料にして、RAG（出力モード 1）で答えさせる。

    Parameters
    ----------
    ctx : NodeContext
        ノードを動かすときに渡すもの。

    Returns
    -------
    NodeResult
        答えと、その回答の JSON（資料は引き継ぐ）。

    Raises
    ------
    WorkflowError
        生成AI が失敗したとき・出力から回答を読めないとき。
    """
    config = dict(ctx.node.config)
    given = ctx.given
    request = ctx.request
    # 受け取った文章が質問そのもの（開始から検索・条件分岐を素通りしてきた）なら、
    # 「元の質問も渡す」でも二重に送らない
    if ctx.input_ports is None:
        from_start = _text_origin(ctx) == ctx.flow.start().id
        question = (
            ctx.state.question if config["includeQuestion"] and not from_start else None
        )
    else:
        config["includeHistory"] = "history" in ctx.input_ports
        config["includeAttachment"] = "attachment" in ctx.input_ports
        question_input = ctx.input_ports.get("question")
        question = question_input.text if question_input is not None else None
    prompt = compose_prompt(config["instruction"], given.text, question)
    ctx.step.inputs = [
        item("送った文章", prompt),
        item(
            "資料",
            f"{given.contexts_count} 件（引用して答える）"
            if given.contexts is not None
            else NONE_TEXT,
        ),
        item("会話履歴", _passed_text(config["includeHistory"], request, SLOT_HISTORY)),
        item(
            "添付ファイル",
            # RAG（資料あり）では、アダプターが添付ファイルを受け取らない
            RAG_ATTACHMENT_TEXT
            if config["includeAttachment"] and given.contexts is not None
            else _passed_text(config["includeAttachment"], request, SLOT_ATTACHMENT),
        ),
    ]
    adapter_request = replace(request, inputs=_inputs_for(request, prompt, config))
    raw = await asyncio.to_thread(
        generate,
        ctx.plan,
        adapter_request,
        given.contexts,
        ctx.deps.chat_runtime_factory,
    )
    answer = answer_text(raw)
    ctx.step.outputs = [item("答え", answer)]
    return NodeResult(replace(given, text=answer, raw=raw))


def _validate_source(input_port: str, source_type: str, output: str) -> None:
    if input_port == "question" and (source_type, output) != ("start", "question"):
        raise GraphError("元の質問には開始ノードの質問だけを接続できます")


def _validate_inputs(inputs: frozenset[str]) -> None:
    if {"documents", "attachment"} <= inputs:
        raise GraphError("検索資料を使う生成AIには添付ファイルを接続できません")


SPEC = NodeSpec(
    validate_input_source=_validate_source,
    validate_inputs=_validate_inputs,
    inputs=(
        PortSpec("text", "文章", "text", "指示と合わせて生成AI に送る文章"),
        PortSpec("question", "元の質問", "text", "受け取った文章に加えて送る元の質問"),
        PortSpec("attachment", "添付ファイル", "file", "生成AI に渡すファイル"),
        PortSpec("history", "会話履歴", "history", "生成AI に渡す過去のやり取り"),
        PortSpec(
            "textData", "付加情報", "textData", "生成AI に渡すライブラリやツールの設定"
        ),
        PortSpec("documents", "資料", "documents", "検索で見つけた引用資料"),
    ),
    outputs=(PortSpec("answer", "答え", "text", "生成AI が作った答え"),),
    type=TYPE,
    config_keys=CONFIG_KEYS,
    parse_config=parse_config,
    run=run,
    compile=compile_plan,
)
