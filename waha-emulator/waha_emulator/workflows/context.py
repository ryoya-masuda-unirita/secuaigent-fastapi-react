"""ワークフローの入出力と、ノードの間で受け渡すもの。

server-local からの 1 回の execute（または画面の試し実行）が `WorkflowRequest` になり、
`engine.py` が開始から線をたどって、`nodes/<種類>.py` のノードを 1 つずつ動かす。
ノードは `NodeContext` を受け取り、`NodeResult`（次に渡すもの）を返す。
"""

import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from embedding_adapter.domain import VectorDBConfig
from embedding_adapter.service.core.jdbc_persistence import open_connection
from generative_ai_adapter.core_mappers import ChatRuntimeFactory
from generative_ai_core.retrieval.runtime import CoreRetrievalRuntime

from waha_emulator.servicerun.sessions import SLOT_TEXTDATA, SlotFile
from waha_emulator.servicerun.stream_file import (
    StreamFile,
    StreamFileError,
    resolve_allowed,
)

if TYPE_CHECKING:
    from waha_emulator.workflows.flow import FlowDefinition, FlowNode

# 試し実行で見せる値の長さの上限（画面が長い資料で埋まらないように）
TRACE_VALUE_MAX_LENGTH = 4000
TRACE_TRUNCATED_SUFFIX = "…（以下略）"
NONE_TEXT = "なし"
NOT_UTF8_MESSAGE = "{name} が UTF-8 ではありません"
TEXT_DATA_STREAM_KEY = "streamfilepath"
TEXT_DATA_FILENAME = "textData.json"


class WorkflowError(Exception):
    """ワークフローの失敗。メッセージをそのまま `/result` の失敗理由にする。"""


@dataclass(frozen=True)
class WorkflowRequest:
    """ワークフローの 1 回の実行への入力。

    Attributes
    ----------
    service_id : str
        execute のサービス ID。
    params : Mapping[str, str]
        execute のクエリパラメータ（sessionid を除く）。
    inputs : Mapping[str, SlotFile]
        アップロードされた入力スロット。
    stream : StreamFile | None
        streamfilepath が指定されたときだけ開いて渡す（終端の書き込み用）。
    stream_allowed_dir : Path | None
        ストリームファイルを書いてよいディレクトリ（STREAM_ALLOWED_DIR）。
    """

    service_id: str
    params: Mapping[str, str]
    inputs: Mapping[str, SlotFile]
    stream: StreamFile | None
    stream_allowed_dir: Path | None = None


class Workflow(Protocol):
    """ワークフロー（servicerun のジョブが動かすもの）。"""

    async def run(self, request: WorkflowRequest) -> str:
        """ワークフローを実行し、outputfile の中身を返す。

        Parameters
        ----------
        request : WorkflowRequest
            入力。

        Returns
        -------
        str
            outputfile の中身。
        """
        ...


@dataclass(frozen=True)
class RuntimeDeps:
    """ノードがアダプタを動かすときに使う、差し替えられる部品。

    Attributes
    ----------
    chat_runtime_factory : ChatRuntimeFactory | None
        core の chat を作る処理（生成AIアダプタ。テストでプロバイダを差し替える）。
    retrieval_runtime_factory : Callable[[], CoreRetrievalRuntime] | None
        core の検索を作る処理（検索アダプタ。テストで差し替える）。
    source_allowed_dir : Path | None
        学習で `filepath` を読んでよいディレクトリ（SOURCE_ALLOWED_DIR）。
    connection_opener : Callable[[VectorDBConfig], Any]
        ベクトルDB（PostgreSQL）への接続を開く関数（削除・同期。テストで差し替える）。
    """

    chat_runtime_factory: ChatRuntimeFactory | None = None
    retrieval_runtime_factory: Callable[[], CoreRetrievalRuntime] | None = None
    source_allowed_dir: Path | None = None
    connection_opener: Callable[[VectorDBConfig], Any] = open_connection


@dataclass(frozen=True)
class NodeOutput:
    """ノードが次に渡すもの。

    Attributes
    ----------
    text : str
        文章（開始は質問、生成AI は答え。検索・条件分岐は受け取った文章をそのまま）。
    raw : str | None
        そのまま回答にする outputfile の中身（生成AI の回答の JSON、埋め込みの TSV）。
        終了がそのまま返す。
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

    node: "FlowNode"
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
    """1 回の実行の結果（試し実行で、ノードごとの記録も見せる）。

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
class RunState:
    """1 回の実行の途中の状態。

    Attributes
    ----------
    run_dir : Path
        この実行の作業ディレクトリ（検索の出力を置く。実行が終わると消える）。
    question : str
        元の質問（チャット以外のワークフローでは空）。
    outputs : dict[str, NodeOutput]
        動いたノードの ID → 次に渡したもの。
    steps : list[TraceStep]
        試し実行の記録。
    """

    run_dir: Path
    question: str
    outputs: dict[str, NodeOutput] = field(default_factory=dict)
    steps: list[TraceStep] = field(default_factory=list)


@dataclass(frozen=True)
class NodeContext:
    """ノードを 1 回動かすときに渡すもの。

    Attributes
    ----------
    flow : FlowDefinition
        ワークフローの定義（上流をたどるときに使う）。
    node : FlowNode
        動かすノード。
    request : WorkflowRequest
        ワークフローへの入力。
    state : RunState
        1 回の実行の途中の状態。
    given : NodeOutput
        受け取ったもの（線でつながった直前のノード、または `config.source` の出力）。
        開始ノードでは、空の文章。
    step : TraceStep
        試し実行の記録（ノードが入出力を書く）。
    plan : Any
        アダプタを動かす定義（生成AI・検索・埋め込みのノードだけ。ほかは None）。
    deps : RuntimeDeps
        アダプタを動かすときの部品。
    """

    flow: "FlowDefinition"
    node: "FlowNode"
    request: WorkflowRequest
    state: RunState
    given: NodeOutput
    step: TraceStep
    plan: Any
    deps: RuntimeDeps
    # None は旧版、辞書は新版の各入力に接続された値を表す。
    input_ports: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class NodeResult:
    """ノードを動かした結果。

    Attributes
    ----------
    output : NodeOutput
        次に渡すもの。
    handle : str | None
        条件分岐でたどる線の出口（`true`・`false`）。それ以外は None。
    final : str | None
        終了ノードが返す outputfile の中身。終了以外は None。
    """

    output: NodeOutput
    handle: str | None = None
    final: str | None = None


def decode_slot(slot: SlotFile, name: str) -> str:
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


def shorten(value: str) -> str:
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


def item(label: str, value: str) -> dict[str, str]:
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
    return {"label": label, "value": shorten(value)}


@dataclass(frozen=True)
class PortSpec:
    """ワークフローのデータポートの公開仕様。"""

    id: str
    label: str
    type: str
    description: str


@dataclass(frozen=True)
class NodeSpec:
    """ノードの種類 1 つの決まりと処理（`nodes/<種類>.py` が 1 つずつ持つ）。

    Attributes
    ----------
    type : str
        保存形式の `type`。
    config_keys : frozenset[str]
        `config` に書ける項目（`source` を含む）。
    parse_config : Callable[[dict[str, Any], str], dict[str, Any]]
        `config` を検証し、省略した項目に既定値を入れて返す（`source` は除く）。
    run : Callable[[NodeContext], Awaitable[NodeResult]]
        ノードを 1 回動かす。
    compile : Callable[[FlowNode, Mapping[str, str]], Any] | None
        接続のプロパティを検証し、アダプタを動かす定義にする（生成AI・検索・埋め込みだけ）。
    accepts_source : bool
        `config.source`（入力にするノード）を書けるか。
    """

    type: str
    config_keys: frozenset[str]
    parse_config: Callable[[dict[str, Any], str], dict[str, Any]]
    run: Callable[[NodeContext], Awaitable[NodeResult]]
    compile: Callable[["FlowNode", Mapping[str, str]], Any] | None = None
    accepts_source: bool = True
    inputs: tuple[PortSpec, ...] = ()
    outputs: tuple[PortSpec, ...] = ()
    validate_input_source: Callable[[str, str, str], None] | None = None
    validate_inputs: Callable[[frozenset[str]], None] | None = None


def write_text_data(request: WorkflowRequest, job_dir: Path) -> Path | None:
    """textData のスロットをジョブのディレクトリに置く（生成AI・検索のアダプタに渡す）。

    SecuAiGent では textData の streamfilepath がプロパティ 42 より優先されるため、
    execute の streamfilepath と同じ制限をかける。JSON として読めない場合は
    アダプタの検証（固定の失敗）に任せる。

    Parameters
    ----------
    request : WorkflowRequest
        ワークフローへの入力。
    job_dir : Path
        ジョブのディレクトリ。

    Returns
    -------
    Path | None
        置いたファイルのパス。textData がなければ None。

    Raises
    ------
    WorkflowError
        textData の streamfilepath が、書き込んでよいディレクトリの外のとき。
    """
    slot = request.inputs.get(SLOT_TEXTDATA)
    if slot is None:
        return None
    allowed_dir = request.stream_allowed_dir
    if allowed_dir is not None:
        try:
            text_data = json.loads(slot.data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            text_data = None
        path = (
            text_data.get(TEXT_DATA_STREAM_KEY) if isinstance(text_data, dict) else None
        )
        if isinstance(path, str) and path.strip():
            try:
                resolve_allowed(path, allowed_dir)
            except StreamFileError as e:
                raise WorkflowError(str(e)) from e
    text_data_path = job_dir / TEXT_DATA_FILENAME
    text_data_path.write_bytes(slot.data)
    return text_data_path
