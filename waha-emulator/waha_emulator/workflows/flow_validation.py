"""ワークフローの線の構造・参照・種類を検証する。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from waha_emulator.nodes.branch import HANDLES as BRANCH_HANDLES
from waha_emulator.workflows.service_ids import WorkflowKind
from waha_emulator.workflows.validation import GraphError

if TYPE_CHECKING:
    from waha_emulator.workflows.flow import FlowEdge, FlowNode

NODE_START = "start"
NODE_LLM = "llm"
NODE_BRANCH = "branch"
NODE_EMBEDDING = "embedding"
NODE_END = "end"
# `config.source` に選べるノード（自分で文章を作るノード）
SOURCE_TYPES = frozenset({NODE_START, NODE_LLM})
MAX_NODES = 50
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
