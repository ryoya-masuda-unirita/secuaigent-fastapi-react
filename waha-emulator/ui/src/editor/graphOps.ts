import type { Edge } from '@xyflow/react';
import type { GraphData, Handle, NodeType, Position, WorkflowKind } from '../api/types';
import { NODE_LABELS, OPERATION_NAMES, defaultConfig } from './nodeDefaults';
import { FLOW_NODE_TYPE, type FlowNode, type FlowNodeData } from './flowTypes';
import { outputPorts, portId } from './ports';

const isControlEdge = (edge: Edge) => portId(edge.sourceHandle) === null && portId(edge.targetHandle) === null;

/** パレットから足せるノード（開始は 1 つで固定）。 */
export const PALETTE_TYPES: readonly NodeType[] = ['llm', 'retrieval', 'branch', 'embedding', 'end'];
export const HANDLE_LABELS: Record<Handle, string> = { true: 'はい', false: 'いいえ' };

export type Check = { ok: true } | { ok: false; reason: string };

export function edgeId(source: string, target: string, handle?: string | null): string {
  return `${source}${handle ? `:${handle}` : ''}->${target}`;
}

/** 線を作る（ID は、両端と出口から決める）。 */
export function makeEdge(source: string, target: string, handle?: string | null): Edge {
  return { id: edgeId(source, target, handle), source, target, sourceHandle: handle ?? null };
}

/** ノードを足す。開始は 1 つで固定のため、足せない。 */
export function canAddNode(type: NodeType): Check {
  if (!PALETTE_TYPES.includes(type)) {
    return { ok: false, reason: `${NODE_LABELS[type]}ノードは足せません` };
  }
  return { ok: true };
}

/** 種類のノードを、指定の位置に作る（ID は、種類の名前に、重ならない番号を付ける）。 */
export function addNode(nodes: FlowNode[], type: NodeType, position: Position): FlowNode {
  const taken = new Set(nodes.map((n) => n.id));
  let id: string = type;
  for (let n = 2; taken.has(id); n += 1) {
    id = `${type}-${n}`;
  }
  return {
    id,
    type: FLOW_NODE_TYPE,
    position: { x: Math.round(position.x), y: Math.round(position.y) },
    deletable: true,
    data: { nodeType: type, label: NODE_LABELS[type], config: defaultConfig(type) },
  };
}

/** あるノードから、線をたどって着けるノードの ID。 */
function reachableFrom(start: string, edges: Edge[]): Set<string> {
  const seen = new Set<string>();
  const stack = [start];
  while (stack.length > 0) {
    const current = stack.pop() as string;
    for (const edge of edges) {
      if (isControlEdge(edge) && edge.source === current && !seen.has(edge.target)) {
        seen.add(edge.target);
        stack.push(edge.target);
      }
    }
  }
  return seen;
}

/** あるノードより前に動くノード（線を逆にたどって着くノード）の ID。 */
export function upstreamOf(nodeId: string, edges: Edge[]): Set<string> {
  const seen = new Set<string>();
  const stack = [nodeId];
  while (stack.length > 0) {
    const current = stack.pop() as string;
    for (const edge of edges) {
      if (isControlEdge(edge) && edge.target === current && !seen.has(edge.source)) {
        seen.add(edge.source);
        stack.push(edge.source);
      }
    }
  }
  return seen;
}

/** 線でつながった直前のノード（入る線は 1 本まで）。 */
export function previousNode(nodes: FlowNode[], edges: Edge[], nodeId: string): FlowNode | null {
  const edge = edges.find((e) => isControlEdge(e) && e.target === nodeId);
  return nodes.find((n) => n.id === edge?.source) ?? null;
}

/** ノードが受け取る文章を作ったノード（開始か生成AI）。検索・条件分岐は文章を素通りさせるため、さかのぼる。 */
export function textOrigin(nodes: FlowNode[], edges: Edge[], nodeId: string): FlowNode | null {
  const pick = (id: string) => {
    const current = nodes.find((n) => n.id === id);
    if (!current) return null;
    const source = current.data.config.source;
    return source ? (nodes.find((n) => n.id === source) ?? null) : previousNode(nodes, edges, id);
  };
  let origin = pick(nodeId);
  // 輪はつなげないが、壊れた定義でも止まるよう、回数に上限を置く
  for (let i = 0; origin && i <= nodes.length; i += 1) {
    if (origin.data.nodeType !== 'retrieval' && origin.data.nodeType !== 'branch') return origin;
    origin = pick(origin.id);
  }
  return null;
}

/** 「入力にする文章」に選べるノード（そのノードより前にある、開始と生成AI）。 */
export function sourceOptions(nodes: FlowNode[], edges: Edge[], nodeId: string): FlowNode[] {
  const upstream = upstreamOf(nodeId, edges);
  return nodes.filter(
    (n) => upstream.has(n.id) && (n.data.nodeType === 'start' || n.data.nodeType === 'llm'),
  );
}

/** あるノードより前にある、検索ノード（後ろの生成AI が資料を使う）。 */
export function upstreamRetrievalNodes(
  nodes: FlowNode[],
  edges: Edge[],
  nodeId: string,
): FlowNode[] {
  const upstream = upstreamOf(nodeId, edges);
  return nodes.filter((n) => n.data.nodeType === 'retrieval' && upstream.has(n.id));
}

/** ワークフローの種類（埋め込みノードがなければチャット。あれば、その何をするか）。 */
export function workflowKind(nodes: readonly { data: FlowNodeData }[]): WorkflowKind {
  const embedding = nodes.find((n) => n.data.nodeType === 'embedding');
  return embedding ? (embedding.data.config.operation ?? 'learn') : 'chat';
}

/** 定義（保存の形）の種類。 */
export function graphKind(graph: Pick<GraphData, 'nodes'>): WorkflowKind {
  const embedding = graph.nodes.find((n) => n.type === 'embedding');
  return embedding ? (embedding.config?.operation ?? 'learn') : 'chat';
}

/** 末尾 * のサービス ID なら、前の部分（受け皿 * は空文字列）。でなければ null。 */
export function wildcardPrefix(serviceId: string): string | null {
  return serviceId.endsWith('*') ? serviceId.slice(0, -1) : null;
}

/** サービス ID がすべて末尾 *（前の部分あり）か（試し実行に接尾辞が要る）。 */
export function needsSuffix(serviceIds: readonly string[]): boolean {
  return (
    serviceIds.length > 0 && serviceIds.every((id) => Boolean(wildcardPrefix(id)))
  );
}

/** 接尾辞の形（英小文字・数字・_ の 1〜40 文字。エミュレーターと同じ）。 */
export const SUFFIX_PATTERN = /^[a-z0-9_]{1,40}$/;

/** 試し実行の添付ファイル・会話履歴を受け取る生成AI ノードがあるか。 */
export interface RunInputReceivers {
  attachment: boolean;
  history: boolean;
}

/**
 * 試し実行の添付ファイル・会話履歴を、どれかの生成AI ノードが受け取るか。
 * 資料を使って答える生成AI（前に検索がある）は、添付を受け取らない（アダプターが使わない）。
 */
export function runInputReceivers(nodes: FlowNode[], edges: Edge[]): RunInputReceivers {
  const llms = nodes.filter((n) => n.data.nodeType === 'llm');
  if (edges.some((edge) => portId(edge.targetHandle) !== null)) {
    const connected = (port: string) => edges.some(
      (edge) => portId(edge.targetHandle) === port && llms.some((node) => node.id === edge.target),
    );
    return { attachment: connected('attachment'), history: connected('history') };
  }
  return {
    attachment: llms.some(
      (n) =>
        (n.data.config.includeAttachment ?? false) &&
        upstreamRetrievalNodes(nodes, edges, n.id).length === 0,
    ),
    history: llms.some((n) => n.data.config.includeHistory ?? false),
  };
}

/** そのノードが線で次に渡す文章の呼び名（線のラベルに使う）。 */
function passedText(nodes: FlowNode[], edges: Edge[], nodeId: string, depth = 0): string {
  const current = nodes.find((n) => n.id === nodeId);
  // 輪はつなげないが、壊れた定義でも止まるよう、深さに上限を置く
  if (!current || depth > nodes.length) return '文章';
  const type = current.data.nodeType;
  if (type === 'start') {
    // 学習・削除・同期のワークフローでは、質問ではなく、ファイルとパラメータが流れる
    return nodes.some((n) => n.data.nodeType === 'embedding') ? 'ファイル・パラメータ' : '質問';
  }
  if (type === 'llm') return '答え';
  if (type === 'embedding') {
    const operation = current.data.config.operation ?? 'learn';
    return operation === 'delete' ? '削除の結果（空）' : `${OPERATION_NAMES[operation]}の結果（TSV）`;
  }
  // 検索・条件分岐は、受け取った文章をそのまま渡す
  const from = current.data.config.source ?? previousNode(nodes, edges, nodeId)?.id;
  return from ? passedText(nodes, edges, from, depth + 1) : '文章';
}

/** 線のラベル（何が流れるか）。前に検索があれば「＋資料」を付ける。 */
export function edgeLabel(nodes: FlowNode[], edges: Edge[], edge: Edge): string {
  const output = portId(edge.sourceHandle);
  if (output !== null) {
    const source = nodes.find((node) => node.id === edge.source);
    return source ? outputPorts(source.data.nodeType, workflowKind(nodes)).find((port) => port.id === output)?.label ?? output : output;
  }
  const text = passedText(nodes, edges, edge.source);
  const source = nodes.find((n) => n.id === edge.source);
  const withDocuments =
    source?.data.nodeType === 'retrieval' ||
    upstreamRetrievalNodes(nodes, edges, edge.source).length > 0;
  const flowing = withDocuments ? `${text}＋資料` : text;
  if (edge.sourceHandle === 'true' || edge.sourceHandle === 'false') {
    return `${HANDLE_LABELS[edge.sourceHandle]}: ${flowing}`;
  }
  return flowing;
}

export type ConnectionPlan =
  { ok: true; edges: Edge[]; added: Edge; replaced: Edge[] } | { ok: false; reason: string };

/**
 * 線を引いたときの結果を決める。同じ出口から出ている線・同じ入口に入っている線は、新しい線で置き換える
 * （1 つの出口・入口に線は 1 本まで。合流・分岐は、条件分岐の出口でだけ作れるため）。
 */
export function planConnection(
  nodes: FlowNode[],
  edges: Edge[],
  link: { source: string | null; target: string | null; sourceHandle?: string | null },
): ConnectionPlan {
  const source = nodes.find((n) => n.id === link.source);
  const target = nodes.find((n) => n.id === link.target);
  if (!source || !target) {
    return { ok: false, reason: '存在しないノードには線を引けません' };
  }
  if (source.id === target.id) {
    return { ok: false, reason: '自分自身には線を引けません' };
  }
  if (source.data.nodeType === 'end') {
    return { ok: false, reason: '終了ノードから線は出せません（終了は、最後に置くノードです）' };
  }
  if (target.data.nodeType === 'start') {
    return { ok: false, reason: '開始ノードへ線は入れられません（開始は、最初に置くノードです）' };
  }
  const handle = link.sourceHandle ?? null;
  if (source.data.nodeType === 'branch' && handle !== 'true' && handle !== 'false') {
    return { ok: false, reason: '条件分岐は、「はい」か「いいえ」の出口から線を引いてください' };
  }
  if (source.data.nodeType !== 'branch' && handle !== null) {
    return { ok: false, reason: '条件分岐ではないノードに、「はい」「いいえ」の出口はありません' };
  }
  const sameExit = (edge: Edge) =>
    edge.source === source.id && (edge.sourceHandle ?? null) === handle;
  const removed = edges.filter((edge) => isControlEdge(edge) && (sameExit(edge) || edge.target === target.id));
  const kept = edges.filter((edge) => !removed.includes(edge));
  if (reachableFrom(target.id, kept).has(source.id)) {
    return { ok: false, reason: '線が輪（ループ）になるため、引けません' };
  }
  const added = makeEdge(source.id, target.id, handle);
  // 同じ線を引き直しただけなら、置き換えたとは言わない
  const replaced = removed.filter((edge) => edge.id !== added.id);
  return { ok: true, edges: [...kept, added], added, replaced };
}

/** 消したあとのノードと線。開始ノードは残し、つながっていた線も消す。 */
export function removeNodes(
  nodes: FlowNode[],
  edges: Edge[],
  ids: readonly string[],
): { nodes: FlowNode[]; edges: Edge[]; blocked: boolean } {
  const removable = new Set(
    ids.filter((id) => nodes.find((n) => n.id === id)?.data.nodeType !== 'start'),
  );
  return {
    nodes: nodes.filter((n) => !removable.has(n.id)),
    edges: edges.filter((e) => (!isControlEdge(e) || !removable.has(e.source)) && !removable.has(e.target)),
    blocked: removable.size < ids.length,
  };
}

/** ノードを足して、ある出口からつなぐ。出口にすでに線があれば、その線の途中に差し込む。 */
export function addConnected(
  nodes: FlowNode[],
  edges: Edge[],
  from: { source: string; sourceHandle: string | null },
  type: NodeType,
  position: Position,
): { nodes: FlowNode[]; edges: Edge[]; node: FlowNode } {
  const existing = edges.find(
    (e) => e.source === from.source && (e.sourceHandle ?? null) === from.sourceHandle,
  );
  if (existing) return insertOnEdge(nodes, edges, existing.id, type, position);
  const node = addNode(nodes, type, position);
  return {
    nodes: [...nodes, node],
    edges: [...edges, makeEdge(from.source, node.id, from.sourceHandle)],
    node,
  };
}

/**
 * 線 A→B の途中にノード N を差し込み、A→N→B にする。N が条件分岐なら N→B は「はい」の出口から、
 * N が終了なら（終了から線は出せないため）A→N だけにする。
 */
export function insertOnEdge(
  nodes: FlowNode[],
  edges: Edge[],
  targetEdgeId: string,
  type: NodeType,
  position: Position,
): { nodes: FlowNode[]; edges: Edge[]; node: FlowNode } {
  const node = addNode(nodes, type, position);
  const edge = edges.find((e) => e.id === targetEdgeId);
  if (!edge) return { nodes: [...nodes, node], edges, node };
  const rest = edges.filter((e) => e.id !== targetEdgeId);
  const into = makeEdge(edge.source, node.id, edge.sourceHandle);
  const next =
    type === 'end' ? [] : [makeEdge(node.id, edge.target, type === 'branch' ? 'true' : null)];
  return { nodes: [...nodes, node], edges: [...rest, into, ...next], node };
}
