"""版 3（線を引けば、前のノードの出力が次のノードに渡る）の保存形式の検証。

ノードの種類ごとの設定の検証と、アダプタを動かす定義（プラン）づくりは `nodes/<種類>.py` に
任せ、ここではワークフロー全体（項目・ノードの数・線のつなぎ方・入力にするノード・
サービス ID）を確かめる。利用者は `{{…}}` を書かない。各ノードは、線でつながった直前の
ノードの出力を入力にし、直前より前の出力を使いたいときだけ `config.source` に上流の
開始・生成AI ノードの ID を書く。条件分岐は「はい」「いいえ」の 2 つの出口を持つ。

学習・削除・同期のワークフローは、開始 → 埋め込み → 終了の 3 つのノードだけで組む。
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from waha_emulator.nodes import NODES
from waha_emulator.nodes.branch import HANDLES as BRANCH_HANDLES
from waha_emulator.workflows import flow_validation as _flow_validation
from waha_emulator.workflows.flow_validation import (
    _check_sources,
    _check_structure,
    _flow_kind,
)
from waha_emulator.workflows.properties import substitute_name, uses_placeholder
from waha_emulator.workflows.service_ids import (
    SAMPLE_SUFFIX,
    WorkflowKind,
    check_service_ids,
)
from waha_emulator.workflows.validation import (
    GRAPH_ID_PATTERN,
    MAX_NAME_LENGTH,
    GraphError,
    number_value,
    service_ids_value,
    text_value,
)

# 既存の import 元を維持する。
EMBEDDING_END_CONFIG = _flow_validation.EMBEDDING_END_CONFIG
EMBEDDING_END_MESSAGE = _flow_validation.EMBEDDING_END_MESSAGE
EMBEDDING_SHAPE_MESSAGE = _flow_validation.EMBEDDING_SHAPE_MESSAGE
MAX_NODES = _flow_validation.MAX_NODES
NODE_BRANCH = _flow_validation.NODE_BRANCH
NODE_EMBEDDING = _flow_validation.NODE_EMBEDDING
NODE_END = _flow_validation.NODE_END
NODE_LLM = _flow_validation.NODE_LLM
NODE_START = _flow_validation.NODE_START
SOURCE_TYPES = _flow_validation.SOURCE_TYPES

FLOW_VERSION = 3
NODE_TYPES = frozenset(NODES)
NODE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
ROOT_KEYS = frozenset({"version", "id", "name", "serviceIds", "nodes", "edges"})
NODE_KEYS = frozenset({"id", "type", "name", "position", "config"})
EDGE_KEYS = frozenset({"source", "target"})
EDGE_OPTIONAL_KEYS = frozenset({"sourceHandle"})
DEFAULT_NODE_POSITION = (0.0, 0.0)


@dataclass(frozen=True)
class FlowNode:
    """版 3 のノード。

    Attributes
    ----------
    id : str
        ワークフローの中で一意なノード ID。
    type : str
        ノードの種類（`start`・`llm`・`retrieval`・`branch`・`end`）。
    name : str
        画面に出す名前。省略すると ID。
    x : float
        画面上の位置（横）。
    y : float
        画面上の位置（縦）。
    config : Mapping[str, Any]
        種類ごとの設定（省略した項目は、既定値を入れて持つ）。
    """

    id: str
    type: str
    name: str
    x: float = DEFAULT_NODE_POSITION[0]
    y: float = DEFAULT_NODE_POSITION[1]
    config: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class FlowEdge:
    """ノードをつなぐ線。

    Attributes
    ----------
    source : str
        出力元のノード ID。
    target : str
        入力先のノード ID。
    handle : str | None
        条件分岐の出口（`true`・`false`）。条件分岐以外の線は None。
    """

    source: str
    target: str
    handle: str | None = None


@dataclass(frozen=True)
class FlowDataEdge:
    """出力ポートから入力ポートへ値を渡す線。"""

    source: str
    source_port: str
    target: str
    target_port: str


@dataclass(frozen=True)
class FlowDefinition:
    """版 3 のワークフロー。

    Attributes
    ----------
    id : str
        ワークフローの ID（保存先のキー）。
    name : str
        名前。
    service_ids : tuple[str, ...]
        このワークフローを呼ぶサービス ID。
    nodes : tuple[FlowNode, ...]
        ノード。
    edges : tuple[FlowEdge, ...]
        線。
    kind : WorkflowKind
        ワークフローの種類（埋め込みノードがなければチャット。あれば、その operation）。
    """

    id: str
    name: str
    service_ids: tuple[str, ...]
    nodes: tuple[FlowNode, ...]
    edges: tuple[FlowEdge, ...]
    kind: WorkflowKind = WorkflowKind.CHAT
    data_edges: tuple[FlowDataEdge, ...] | None = None

    def node(self, node_id: str) -> FlowNode:
        """ID からノードを返す（検証済みの定義だけで呼ぶ）。

        Parameters
        ----------
        node_id : str
            ノード ID。

        Returns
        -------
        FlowNode
            ノード。
        """
        return next(node for node in self.nodes if node.id == node_id)

    def start(self) -> FlowNode:
        """開始ノードを返す（検証済みの定義だけで呼ぶ）。

        Returns
        -------
        FlowNode
            開始ノード。
        """
        return next(node for node in self.nodes if node.type == NODE_START)

    def previous_id(self, node_id: str) -> str | None:
        """線でつながった直前のノードの ID を返す（入る線は 1 本まで）。

        Parameters
        ----------
        node_id : str
            ノード ID。

        Returns
        -------
        str | None
            直前のノードの ID（開始ノードは None）。
        """
        return next((e.source for e in self.edges if e.target == node_id), None)

    def uses_placeholder(self) -> bool:
        """ノードの接続の値に `{name}`（サービス ID の接尾辞）を使っているかを返す。

        Returns
        -------
        bool
            使っていれば True。
        """
        return any(
            uses_placeholder(node.config.get("properties") or {}) for node in self.nodes
        )

    def next_id(self, node_id: str, handle: str | None = None) -> str | None:
        """ノードから出る線の、入力先のノード ID を返す。

        Parameters
        ----------
        node_id : str
            出力元のノード ID。
        handle : str | None
            条件分岐の出口（`true`・`false`）。条件分岐以外は None。

        Returns
        -------
        str | None
            入力先のノード ID。線がなければ None。
        """
        return next(
            (
                e.target
                for e in self.edges
                if e.source == node_id and e.handle == handle
            ),
            None,
        )


def _source_value(raw: dict[str, Any], where: str) -> str | None:
    """入力にするノード（`config.source`）を取り出す（使えるかは、後で確かめる）。

    Parameters
    ----------
    raw : dict[str, Any]
        JSON の `config`。
    where : str
        エラーメッセージに出す場所。

    Returns
    -------
    str | None
        ノード ID。省略は None（線でつながった直前のノード）。

    Raises
    ------
    GraphError
        ノード ID の形でないとき。
    """
    source = raw.get("source")
    if source is None:
        return None
    if not isinstance(source, str) or NODE_ID_PATTERN.fullmatch(source) is None:
        raise GraphError(f"{where}: config.source は、ノードの ID にしてください")
    return source


def _config(node_type: str, raw: Any, where: str) -> dict[str, Any]:
    """ノードの設定を、ノードの種類のファイルで検証し、既定値を入れて返す。

    Parameters
    ----------
    node_type : str
        ノードの種類。
    raw : Any
        JSON の `config`。
    where : str
        エラーメッセージに出す場所（`ノード「…」`）。

    Returns
    -------
    dict[str, Any]
        設定。`source` を書けるノードは `source`（省略は None）を持つ。

    Raises
    ------
    GraphError
        設定が不正なとき。
    """
    if not isinstance(raw, dict):
        raise GraphError(f"{where}: config はオブジェクトにしてください")
    spec = NODES[node_type]
    unknown = set(raw) - spec.config_keys
    if unknown:
        raise GraphError(f"{where}: config に未知の項目があります: {sorted(unknown)}")
    config = spec.parse_config(raw, where)
    if spec.accepts_source:
        config["source"] = _source_value(raw, where)
    return config


def _node(raw: Any, index: int) -> FlowNode:
    """JSON の 1 つのノードを読む。

    Parameters
    ----------
    raw : Any
        JSON のノード。
    index : int
        ノードの位置（エラーメッセージ用）。

    Returns
    -------
    FlowNode
        ノード。

    Raises
    ------
    GraphError
        ノードが不正なとき。
    """
    where = f"nodes[{index}]"
    if not isinstance(raw, dict):
        raise GraphError(f"{where} はオブジェクトにしてください")
    unknown = set(raw) - NODE_KEYS
    if unknown:
        raise GraphError(f"{where}: 未知の項目です: {sorted(unknown)}")
    node_id = raw.get("id")
    if not isinstance(node_id, str) or NODE_ID_PATTERN.fullmatch(node_id) is None:
        raise GraphError(f"{where}.id は英数字・-・_ の 1〜64 文字にしてください")
    where = f"ノード「{node_id}」"
    node_type = raw.get("type")
    if not isinstance(node_type, str) or node_type not in NODE_TYPES:
        raise GraphError(f"{where}: type は {sorted(NODE_TYPES)} のどれかです")
    name = text_value(raw.get("name", node_id), f"{where}.name", MAX_NAME_LENGTH)
    x, y = DEFAULT_NODE_POSITION
    if "position" in raw:
        position = raw["position"]
        if not isinstance(position, dict) or set(position) != {"x", "y"}:
            raise GraphError(f"{where}: position は x と y を持つオブジェクトです")
        x = number_value(position["x"], f"{where}.position.x")
        y = number_value(position["y"], f"{where}.position.y")
    config = _config(node_type, raw.get("config", {}), where)
    return FlowNode(node_id, node_type, name, x, y, config)


def _edge(raw: Any, index: int) -> FlowEdge:
    """JSON の 1 本の線を読む。

    Parameters
    ----------
    raw : Any
        JSON の線。
    index : int
        線の位置（エラーメッセージ用）。

    Returns
    -------
    FlowEdge
        線。

    Raises
    ------
    GraphError
        線が不正なとき。
    """
    where = f"edges[{index}]"
    if (
        not isinstance(raw, dict)
        or not EDGE_KEYS <= set(raw)
        or set(raw) - EDGE_KEYS - EDGE_OPTIONAL_KEYS
    ):
        raise GraphError(
            f"{where} は source と target（と、あれば sourceHandle）を持つオブジェクトにしてください"
        )
    source, target = raw["source"], raw["target"]
    if not isinstance(source, str) or not isinstance(target, str):
        raise GraphError(f"{where}: source と target は文字列にしてください")
    handle = raw.get("sourceHandle")
    # 文字列でない値（配列・オブジェクト）は、集合の検索で TypeError になるため、先に型で弾く
    if handle is not None and (
        not isinstance(handle, str) or handle not in BRANCH_HANDLES
    ):
        raise GraphError(
            f"{where}: sourceHandle は {sorted(BRANCH_HANDLES)} のどちらかです"
        )
    return FlowEdge(source, target, handle)


def parse_flow(data: Any) -> FlowDefinition:
    """JSON（読み込み済み）からワークフローの定義を作る。

    接続（プロパティ）の検証と環境変数の展開は `compile_flow` で行う。

    Parameters
    ----------
    data : Any
        JSON の値。

    Returns
    -------
    FlowDefinition
        定義。

    Raises
    ------
    GraphError
        定義が不正なとき。
    """
    if not isinstance(data, dict):
        raise GraphError("ワークフローの定義はオブジェクトにしてください")
    if type(data.get("version")) is int and data["version"] == 5:
        from waha_emulator.workflows.flow_migration import inputs_as_edges
        from waha_emulator.workflows.flow_v4 import parse_flow_v4

        return parse_flow_v4(inputs_as_edges(data))
    if type(data.get("version")) is int and data["version"] == 4:
        # 版 4 の解析はこのモジュールの型も使うため、実行時に読み込む。
        from waha_emulator.workflows.flow_v4 import parse_flow_v4

        return parse_flow_v4(data)
    unknown = set(data) - ROOT_KEYS
    if unknown:
        raise GraphError(f"未知の項目です: {sorted(unknown)}")
    version = data.get("version")
    # 3.0 や True を、3 として通さない（bool は int の仲間のため、型で確かめる）
    if type(version) is not int or version != FLOW_VERSION:
        raise GraphError("未対応の version です。版 3・4・5 の定義を使ってください")
    flow_id = data.get("id")
    if not isinstance(flow_id, str) or GRAPH_ID_PATTERN.fullmatch(flow_id) is None:
        raise GraphError("id は英小文字・数字・-・_ の 1〜64 文字にしてください")
    name = text_value(data.get("name"), "name", MAX_NAME_LENGTH)
    service_ids = service_ids_value(data.get("serviceIds"))
    raw_nodes, raw_edges = data.get("nodes"), data.get("edges")
    if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
        raise GraphError("nodes と edges は配列にしてください")
    nodes = tuple(_node(raw, i) for i, raw in enumerate(raw_nodes))
    edges = tuple(_edge(raw, i) for i, raw in enumerate(raw_edges))
    outgoing = _check_structure(nodes, edges)
    _check_sources(nodes, outgoing)
    kind = _flow_kind(nodes, edges)
    flow = FlowDefinition(flow_id, name, service_ids, nodes, edges, kind)
    check_service_ids(service_ids, kind, flow.uses_placeholder())
    return flow


def compile_flow(
    flow: FlowDefinition, environ: Mapping[str, str], suffix: str | None = None
) -> dict[str, Any]:
    """生成AI・検索・埋め込みノードの接続を検証し、アダプタを動かす定義にする。

    `{name}` を接尾辞に置き換え、`${環境変数}` を展開し、アダプタの保存時チェックを通す。

    Parameters
    ----------
    flow : FlowDefinition
        ワークフローの定義。
    environ : Mapping[str, str]
        環境変数。
    suffix : str | None
        末尾 `*` のサービス ID で呼ばれたときの接尾辞。None なら、`{name}` を使う
        ワークフローは検証用の接尾辞（`x`）で確かめる。

    Returns
    -------
    dict[str, Any]
        ノードの ID → アダプタを動かす定義（ノードの種類のファイルが作るもの）。

    Raises
    ------
    GraphError
        接続が不正なとき（メッセージに、どのノードかを含める）。
    """
    name = SAMPLE_SUFFIX if suffix is None else suffix
    plans: dict[str, Any] = {}
    connected = {
        node_id for edge in flow.edges for node_id in (edge.source, edge.target)
    }
    for node in flow.nodes:
        # 仮置きした検索は実行されないため、接続や環境変数の検証は線をつないでから行う。
        if node.type == "retrieval" and node.id not in connected:
            continue
        spec = NODES[node.type]
        if spec.compile is None:
            continue
        properties = node.config.get("properties") or {}
        substituted = replace(
            node,
            config={**node.config, "properties": substitute_name(properties, name)},
        )
        plans[node.id] = spec.compile(substituted, environ)
    return plans
