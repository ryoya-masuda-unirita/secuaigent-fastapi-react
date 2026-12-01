"""検索ノード（`retrieval`）。検索アダプタ（retrieval-adapter の App）を 1 回動かす。

前から来た文章で社内文書を検索し、見つけた資料（RAG Context JSON）と、受け取った文章を
次に渡す。あとの生成AI ノードが、資料を引用して答える。

| 入力 | 検索アダプタへの渡し方 |
|---|---|
| 受け取った文章 | index 0（検索文字列・文字） |
| `textdata` | プロパティ 52（SecuAiGent textData JSON file path） |
| ノードの `properties` | そのままのプロパティ（`RetrievalPropertyIds` の名前） |

検索アダプタは出力モード 1（`RAG_CONTEXT_JSON_V1`）で、ノードの作業ディレクトリに
RAG Context JSON を書く。アダプタは同期処理のため、別スレッドで動かす。
"""

import asyncio
import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from generative_ai_core.retrieval.runtime import CoreRetrievalRuntime
from retrieval_adapter import waha as retrieval_waha
from retrieval_adapter.app import App as RetrievalApp
from retrieval_adapter.constants import (
    OUT_MODE_RAG_CONTEXT_JSON_V1,
    VENDOR_NAMES,
    RetrievalPropertyIds,
)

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
from waha_emulator.workflows.properties import RETRIEVAL, parse_properties
from waha_emulator.workflows.validation import GraphError

if TYPE_CHECKING:
    # flow.py がノードの一覧を読むため、実行時には読まない（循環を避ける）
    from waha_emulator.workflows.flow import FlowNode

logger = logging.getLogger(__name__)

TYPE = "retrieval"
CONFIG_KEYS = frozenset({"properties", "source"})
VIEW_NAME = "rag-context.json"
INDEX_QUERY = 0
COLUMN_NAME = "検索文字列"
CONTEXTS_KEY = "contexts"
CONTENT_KEY = "content"
CONTEXTS_SEPARATOR = "\n\n"
FAILED_PREFIX = "検索アダプタの実行に失敗しました"
OUTPUT_MISSING_MESSAGE = "検索アダプタが出力ファイルを書きませんでした"
OUTPUT_UNREADABLE_MESSAGE = "検索アダプタの出力（RAG Context JSON）を読めません"


@dataclass(frozen=True)
class RetrievalPlan:
    """検索ノードでアダプタを動かす定義。

    Attributes
    ----------
    properties : Mapping[int, str]
        検索アダプタのプロパティ（`RetrievalPropertyIds` の ID → 値。`${…}` は展開済み）。
    """

    properties: Mapping[int, str]

    def describe(self) -> str:
        """ログに出す要約（API キーなどの値は出さない）。

        Returns
        -------
        str
            ベンダーとモデル名。
        """
        vendor = self.properties.get(RetrievalPropertyIds.VENDOR, "")
        model = self.properties.get(RetrievalPropertyIds.MODEL_NAME, "")
        return f"vendor={VENDOR_NAMES.get(vendor, vendor)}, model={model}"


@dataclass(frozen=True)
class RetrievalJob:
    """検索アダプタに渡す 1 回分の列とプロパティ。

    Attributes
    ----------
    columns : list[retrieval_waha.ColumnInformation]
        列の定義。
    record : list[retrieval_waha.ColumnData]
        列の値。
    properties : dict[int, str]
        プロパティ（検索アダプタの ID → 値）。
    """

    columns: list[retrieval_waha.ColumnInformation]
    record: list[retrieval_waha.ColumnData]
    properties: dict[int, str]


def parse_config(raw: dict[str, Any], where: str) -> dict[str, Any]:
    """検索ノードの設定（接続）を検証する。

    Parameters
    ----------
    raw : dict[str, Any]
        JSON の `config`。
    where : str
        エラーメッセージに出す場所。

    Returns
    -------
    dict[str, Any]
        `properties`。

    Raises
    ------
    GraphError
        設定が不正なとき。
    """
    properties = raw.get("properties", {})
    if not isinstance(properties, dict):
        raise GraphError(f"{where}: config.properties はオブジェクトにしてください")
    return {"properties": properties}


def compile_plan(node: "FlowNode", environ: Mapping[str, str]) -> RetrievalPlan:
    """接続のプロパティを検証し、検索アダプタを動かす定義にする。

    Parameters
    ----------
    node : FlowNode
        検索ノード（`{name}` は置き換え済み）。
    environ : Mapping[str, str]
        環境変数。

    Returns
    -------
    RetrievalPlan
        アダプタを動かす定義。

    Raises
    ------
    GraphError
        接続が不正なとき。
    """
    return RetrievalPlan(
        parse_properties(
            node.config["properties"], environ, f"ノード「{node.id}」", RETRIEVAL
        )
    )


@cache
def _names_by_id() -> dict[int, str]:
    """プロパティ ID → 名前の対応（ログ用。一度だけ作る）。

    Returns
    -------
    dict[int, str]
        ID → 名前。
    """
    return {value: name for name, value in RetrievalPropertyIds.by_name().items()}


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


def build_job(
    plan: RetrievalPlan, query: str, job_dir: Path, text_data_path: Path | None
) -> RetrievalJob:
    """検索アダプタの列・プロパティを作る。

    Parameters
    ----------
    plan : RetrievalPlan
        アダプタを動かす定義。
    query : str
        検索文字列。
    job_dir : Path
        書き込み先のディレクトリ。
    text_data_path : Path | None
        置いた textData。あれば検索アダプタにも渡す。

    Returns
    -------
    RetrievalJob
        検索アダプタの入力。
    """
    properties = dict(plan.properties)
    properties[RetrievalPropertyIds.OUTPUT_DIR] = str(job_dir)
    if text_data_path is not None:
        properties[RetrievalPropertyIds.TEXT_DATA_JSON_FILE_PATH] = str(text_data_path)
    columns = [
        retrieval_waha.ColumnInformation(
            COLUMN_NAME, retrieval_waha.ColumnType.CHAR, INDEX_QUERY
        )
    ]
    record = [retrieval_waha.ColumnData.char(query)]
    return RetrievalJob(columns, record, properties)


def run_adapter(
    job: RetrievalJob,
    retrieval_runtime_factory: Callable[[], CoreRetrievalRuntime] | None,
) -> None:
    """Waha! と同じ順序で検索アダプタを呼ぶ。

    set_property → connect（出力モード 1）→ set_column_information → set_view_name →
    before_execute → write。

    Parameters
    ----------
    job : RetrievalJob
        列とプロパティ。
    retrieval_runtime_factory : Callable[[], CoreRetrievalRuntime] | None
        core の検索を作る処理（テストで差し替える）。
    """
    app = RetrievalApp(retrieval_runtime_factory)
    for prop_id, value in job.properties.items():
        app.set_property(prop_id, value)
    app.connect(OUT_MODE_RAG_CONTEXT_JSON_V1)
    for column in job.columns:
        app.validate_column_information(column)
    app.set_column_information(job.columns)
    app.set_view_name(VIEW_NAME)
    app.before_execute()
    app.write(job.record)


def retrieve(
    plan: RetrievalPlan,
    request: WorkflowRequest,
    query: str,
    job_dir: Path,
    retrieval_runtime_factory: Callable[[], CoreRetrievalRuntime] | None,
) -> Path:
    """検索アダプタを動かし、RAG Context JSON をディレクトリに書かせる。

    Parameters
    ----------
    plan : RetrievalPlan
        アダプタを動かす定義。
    request : WorkflowRequest
        ワークフローへの入力（textData があれば、検索アダプタにも渡す）。
    query : str
        検索文字列。
    job_dir : Path
        書き込み先のディレクトリ（呼び出し側が、使い終わるまで残す）。
    retrieval_runtime_factory : Callable[[], CoreRetrievalRuntime] | None
        core の検索を作る処理。

    Returns
    -------
    Path
        書かれた RAG Context JSON のパス。

    Raises
    ------
    WorkflowError
        検索アダプタが失敗した・出力がない・読めないとき。textData の streamfilepath が
        許可の外のとき。
    """
    job = build_job(plan, query, job_dir, write_text_data(request, job_dir))
    logger.info(
        "node retrieval: serviceId=%s, %s, columns=%s, properties=%s",
        request.service_id,
        plan.describe(),
        [(c.index, c.col_type.name) for c in job.columns],
        _property_names(job.properties),
    )
    try:
        run_adapter(job, retrieval_runtime_factory)
    except Exception as e:
        logger.warning(
            "retrieval adapter failed: serviceId=%s, error=%s",
            request.service_id,
            type(e).__name__,
        )
        raise WorkflowError(f"{FAILED_PREFIX}: {e}") from e
    output = job_dir / VIEW_NAME
    if not output.exists():
        raise WorkflowError(OUTPUT_MISSING_MESSAGE)
    return output


def contexts_text(path: Path) -> tuple[str, int]:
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
        raise WorkflowError(OUTPUT_UNREADABLE_MESSAGE) from e
    if not isinstance(contexts, list):
        raise WorkflowError(OUTPUT_UNREADABLE_MESSAGE)
    items = [c for c in contexts if isinstance(c, dict)]
    text = CONTEXTS_SEPARATOR.join(str(c.get(CONTENT_KEY, "")) for c in items)
    return text, len(items)


async def run(ctx: NodeContext) -> NodeResult:
    """検索ノードを動かし、受け取った文章に資料を付けて渡す。

    Parameters
    ----------
    ctx : NodeContext
        ノードを動かすときに渡すもの。

    Returns
    -------
    NodeResult
        受け取った文章と、見つけた資料。

    Raises
    ------
    WorkflowError
        検索アダプターが失敗した・出力を読めないとき。
    """
    given = ctx.given
    ctx.step.inputs = [item("検索した文章", given.text)]
    node_dir = ctx.state.run_dir / ctx.node.id
    node_dir.mkdir()
    path = await asyncio.to_thread(
        retrieve,
        ctx.plan,
        ctx.request,
        given.text,
        node_dir,
        ctx.deps.retrieval_runtime_factory,
    )
    text, count = contexts_text(path)
    logger.info("node retrieval finished: contexts=%d", count)
    ctx.step.outputs = [
        item(f"資料（{count} 件）", text or NONE_TEXT),
        item("次に渡した文章", given.text),
    ]
    return NodeResult(replace(given, contexts=path, contexts_count=count))


SPEC = NodeSpec(
    inputs=(
        PortSpec("text", "検索する文章", "text", "資料を探すための文章"),
        PortSpec("textData", "付加情報", "textData", "検索に渡す付加情報"),
    ),
    outputs=(
        PortSpec("text", "文章", "text", "受け取った文章"),
        PortSpec("documents", "資料", "documents", "検索で見つかった資料"),
    ),
    type=TYPE,
    config_keys=CONFIG_KEYS,
    parse_config=parse_config,
    run=run,
    compile=compile_plan,
)
