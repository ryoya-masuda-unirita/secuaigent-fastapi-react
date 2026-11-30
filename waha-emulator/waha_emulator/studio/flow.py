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

from waha_emulator.studio.nodes import NODES
from waha_emulator.studio.nodes.branch import HANDLES as BRANCH_HANDLES
from waha_emulator.studio.properties import substitute_name, uses_placeholder
from waha_emulator.studio.service_ids import (
    SAMPLE_SUFFIX,
    WorkflowKind,
    check_service_ids,
)
from waha_emulator.studio.validation import (
    GRAPH_ID_PATTERN,
    MAX_NAME_LENGTH,
    GraphError,
    number_value,
    service_ids_value,
    text_value,
)

FLOW_VERSION = 3
NODE_START = "start"
NODE_LLM = "llm"
NODE_BRANCH = "branch"
NODE_EMBEDDING = "embedding"
NODE_END = "end"
NODE_TYPES = frozenset(NODES)
# `config.source` に選べるノード（自分で文章を作るノード）
SOURCE_TYPES = frozenset({NODE_START, NODE_LLM})
MAX_NODES = 50
NODE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
ROOT_KEYS = frozenset({"version", "id", "name", "serviceIds", "nodes", "edges"})
NODE_KEYS = frozenset({"id", "type", "name", "position", "config"})
EDGE_KEYS = frozenset({"source", "target"})
EDGE_OPTIONAL_KEYS = frozenset({"sourceHandle"})
DEFAULT_NODE_POSITION = (0.0, 0.0)
EMBEDDING_SHAPE_MESSAGE = (
    "学習・削除・同期のワークフローは、開始 → 埋め込み → 終了の 3 つのノードだけで"
    "組んでください（埋め込みは 1 つ。生成AI・検索・条件分岐とは混ぜられません）"
)
EMBEDDING_END_MESSAGE = (
    "学習・削除・同期のワークフローの終了は、埋め込みの結果をそのまま返します"
    "（決まった文・入力にするノードは書けません）"
)
# 埋め込みの結果は、移植元の Waha! では TSV そのもの。終了が JSON に包まないよう、設定を持たせない
EMBEDDING_END_CONFIG: Mapping[str, Any] = {"source": None, "fixedText": None}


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
    if node_type not in NODE_TYPES:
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


def _check_structure(
    nodes: tuple[FlowNode, ...], edges: tuple[FlowEdge, ...]
) -> dict[str, list[str]]:
    """ノードの数と、線のつなぎ方（出口・合流・輪・到達・行き止まり）を確かめる。

    Parameters
    ----------
    nodes : tuple[FlowNode, ...]
        ノード。
    edges : tuple[FlowEdge, ...]
        線。

    Returns
    -------
    dict[str, list[str]]
        ノード ID → 出る線の入力先（参照の検証に使う）。

    Raises
    ------
    GraphError
        ノードの数・線・つなぎ方が不正なとき。
    """
    if len(nodes) > MAX_NODES:
        raise GraphError(f"ノードは {MAX_NODES} 個までです")
    ids = [node.id for node in nodes]
    if len(set(ids)) != len(ids):
        raise GraphError("ノードの id に重複があります")
    starts = [node for node in nodes if node.type == NODE_START]
    if len(starts) != 1:
        raise GraphError("start ノードは 1 つにしてください")
    if not any(node.type == NODE_END for node in nodes):
        raise GraphError("end ノードは 1 つ以上必要です")
    known = set(ids)
    by_id = {node.id: node for node in nodes}
    edges_from: dict[str, list[FlowEdge]] = {node_id: [] for node_id in ids}
    incoming: dict[str, int] = {node_id: 0 for node_id in ids}
    for edge in edges:
        if edge.source not in known or edge.target not in known:
            raise GraphError(
                f"線「{edge.source} → {edge.target}」の端に、存在しないノードがあります"
            )
        if by_id[edge.target].type == NODE_START:
            raise GraphError("start ノードへ入る線は引けません")
        if by_id[edge.source].type == NODE_END:
            raise GraphError("end ノードから出る線は引けません")
        edges_from[edge.source].append(edge)
        incoming[edge.target] += 1
    for node in nodes:
        _check_outgoing(node, edges_from[node.id])
    for node_id, count in incoming.items():
        if count > 1:
            raise GraphError(
                f"つなぎ方が不正です: ノード「{node_id}」に複数の線が入っています（合流は、まだ作れません）"
            )
    outgoing = {node_id: [e.target for e in out] for node_id, out in edges_from.items()}
    _check_acyclic(ids, outgoing)
    reachable = _reachable(starts[0].id, outgoing)
    for node in nodes:
        # 検索ノードは接続先を設定するために、線を引く前の状態でも保存できる。
        # 線がある未到達ノードは従来どおり不正とする。
        if node.type == "retrieval" and not incoming[node.id] and not outgoing[node.id]:
            continue
        if node.id not in reachable:
            raise GraphError(
                f"つなぎ方が不正です: ノード「{node.id}」に、開始から到達できません"
            )
        if node.type != NODE_END and not outgoing[node.id]:
            raise GraphError(
                f"つなぎ方が不正です: ノード「{node.id}」から先に、線がありません（行き止まり）"
            )
    return outgoing


def _check_outgoing(node: FlowNode, out: list[FlowEdge]) -> None:
    """ノードから出る線が、そのノードの種類に合うことを確かめる。

    条件分岐は、「はい」（true）と「いいえ」（false）の線を 1 本ずつ。それ以外は、1 本まで
    で、出口（sourceHandle）は付けない。

    Parameters
    ----------
    node : FlowNode
        ノード。
    out : list[FlowEdge]
        そのノードから出る線。

    Raises
    ------
    GraphError
        線の数・出口が合わないとき。
    """
    if node.type == NODE_BRANCH:
        if sorted(edge.handle or "" for edge in out) != sorted(BRANCH_HANDLES):
            raise GraphError(
                f"つなぎ方が不正です: 条件分岐「{node.id}」には、「はい」（true）と"
                "「いいえ」（false）の線を 1 本ずつ引いてください"
            )
        return
    if len(out) > 1:
        raise GraphError(
            f"つなぎ方が不正です: ノード「{node.id}」から複数の線は出せません"
        )
    if any(edge.handle is not None for edge in out):
        raise GraphError(
            f"つなぎ方が不正です: ノード「{node.id}」は条件分岐ではないため、sourceHandle は書けません"
        )


def _check_acyclic(ids: list[str], outgoing: Mapping[str, list[str]]) -> None:
    """線が輪（ループ）になっていないことを確かめる。

    Parameters
    ----------
    ids : list[str]
        すべてのノード ID。
    outgoing : Mapping[str, list[str]]
        ノード ID → 出る線の入力先。

    Raises
    ------
    GraphError
        輪があるとき。
    """
    state: dict[str, int] = {}  # 0 未訪問 / 1 たどり中 / 2 済み

    def visit(node_id: str) -> None:
        """深さ優先で、たどり中のノードに戻ったら輪とする。

        Parameters
        ----------
        node_id : str
            たどるノードの ID。

        Raises
        ------
        GraphError
            たどり中のノードに戻る線（輪）があるとき。
        """
        state[node_id] = 1
        for target in outgoing[node_id]:
            current = state.get(target, 0)
            if current == 1:
                raise GraphError("つなぎ方が不正です: 線が輪になっています")
            if current == 0:
                visit(target)
        state[node_id] = 2

    for node_id in ids:
        if state.get(node_id, 0) == 0:
            visit(node_id)


def _reachable(start_id: str, outgoing: Mapping[str, list[str]]) -> set[str]:
    """開始から線をたどって到達できるノードの ID を返す。

    Parameters
    ----------
    start_id : str
        開始ノードの ID。
    outgoing : Mapping[str, list[str]]
        ノード ID → 出る線の入力先。

    Returns
    -------
    set[str]
        到達できるノード ID（開始を含む）。
    """
    seen = {start_id}
    stack = [start_id]
    while stack:
        for target in outgoing[stack.pop()]:
            if target not in seen:
                seen.add(target)
                stack.append(target)
    return seen


def _ancestors(node_id: str, outgoing: Mapping[str, list[str]]) -> set[str]:
    """あるノードより前に実行されうるノード（線を逆にたどって着くノード）を返す。

    Parameters
    ----------
    node_id : str
        ノード ID。
    outgoing : Mapping[str, list[str]]
        ノード ID → 出る線の入力先。

    Returns
    -------
    set[str]
        上流のノード ID（自分自身は含まない）。
    """
    parents: dict[str, list[str]] = {}
    for source, targets in outgoing.items():
        for target in targets:
            parents.setdefault(target, []).append(source)
    seen: set[str] = set()
    stack = list(parents.get(node_id, []))
    while stack:
        current = stack.pop()
        if current not in seen:
            seen.add(current)
            stack.extend(parents.get(current, []))
    return seen


def _check_sources(
    nodes: tuple[FlowNode, ...], outgoing: Mapping[str, list[str]]
) -> None:
    """`config.source`（入力にするノード）が、使えるノードであることを確かめる。

    使えるのは、そのノードより前に動く、開始・生成AI のノード。

    Parameters
    ----------
    nodes : tuple[FlowNode, ...]
        ノード。
    outgoing : Mapping[str, list[str]]
        ノード ID → 出る線の入力先。

    Raises
    ------
    GraphError
        使えないノードのとき（どのノードかを含める）。
    """
    by_id = {node.id: node for node in nodes}
    for node in nodes:
        source_id = node.config.get("source")
        if source_id is None:
            continue
        where = f"ノード「{node.id}」: 入力にするノード「{source_id}」"
        source = by_id.get(source_id)
        if source is None:
            raise GraphError(f"{where}がありません")
        if source.type not in SOURCE_TYPES:
            raise GraphError(f"{where}は、開始か生成AI のノードにしてください")
        if source_id not in _ancestors(node.id, outgoing):
            raise GraphError(f"{where}は、このノードより前に動きません")


def _flow_kind(
    nodes: tuple[FlowNode, ...], edges: tuple[FlowEdge, ...]
) -> WorkflowKind:
    """ワークフローの種類を決め、学習・削除・同期のワークフローの形を確かめる。

    Parameters
    ----------
    nodes : tuple[FlowNode, ...]
        ノード（構造は検証済み）。
    edges : tuple[FlowEdge, ...]
        線。

    Returns
    -------
    WorkflowKind
        埋め込みノードがなければチャット。あれば、その operation。

    Raises
    ------
    GraphError
        埋め込みのワークフローが、開始 → 埋め込み → 終了の形でないとき。
    """
    embeddings = [node for node in nodes if node.type == NODE_EMBEDDING]
    if not embeddings:
        return WorkflowKind.CHAT
    types = sorted(node.type for node in nodes)
    if types != sorted([NODE_START, NODE_EMBEDDING, NODE_END]):
        raise GraphError(EMBEDDING_SHAPE_MESSAGE)
    end = next(node for node in nodes if node.type == NODE_END)
    if dict(end.config) != EMBEDDING_END_CONFIG:
        raise GraphError(f"ノード「{end.id}」: {EMBEDDING_END_MESSAGE}")
    # 構造の検証（到達・行き止まりなし・合流なし）で、開始 → 埋め込み → 終了の 1 本に決まる
    return WorkflowKind(embeddings[0].config["operation"])


def parse_flow(data: Any) -> FlowDefinition:
    """JSON（読み込み済み）から、版 3 のワークフローの定義を作る。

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
    unknown = set(data) - ROOT_KEYS
    if unknown:
        raise GraphError(f"未知の項目です: {sorted(unknown)}")
    version = data.get("version")
    # 3.0 や True を、3 として通さない（bool は int の仲間のため、型で確かめる）
    if type(version) is not int or version != FLOW_VERSION:
        raise GraphError(
            f"未対応の version です（このデータは {FLOW_VERSION}）。"
            f"画面で版 {FLOW_VERSION} として作り直してください"
        )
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
