import type { Edge } from '@xyflow/react';
import type { GraphEdgeData, NodeConfig, NodeType } from '../api/types';
import { DEFAULT_SPLIT_LENGTH } from './nodeDefaults';
import { compatiblePorts, dataHandle, inputPorts, outputPorts, portId } from './ports';

/** 版 4 の線を React Flow のハンドルに変換する。 */
export function edgeFromGraph(edge: GraphEdgeData): Edge {
  const data = edge.kind === 'data';
  const sourceHandle = data ? dataHandle(edge.sourceHandle ?? '') : (edge.sourceHandle ?? null);
  const targetHandle = data ? dataHandle(edge.targetHandle ?? '') : null;
  return {
    id: JSON.stringify([edge.kind ?? 'control', edge.source, sourceHandle, edge.target, targetHandle]),
    source: edge.source,
    target: edge.target,
    sourceHandle,
    targetHandle,
  };
}

/** 入出力を含む線を版 4 の保存形式にする。 */
export function edgeToGraph(edge: Edge): GraphEdgeData {
  const output = portId(edge.sourceHandle);
  const input = portId(edge.targetHandle);
  if ((output === null) !== (input === null) || output === '' || input === '') {
    throw new Error('データ線の両端には入出力を指定してください');
  }
  if (output !== null && input !== null) {
    return { kind: 'data', source: edge.source, sourceHandle: output, target: edge.target, targetHandle: input };
  }
  return {
    kind: 'control',
    source: edge.source,
    target: edge.target,
    ...(edge.sourceHandle === 'true' || edge.sourceHandle === 'false' ? { sourceHandle: edge.sourceHandle } : {}),
  };
}

/** 入力は線で表し、旧版のチェックや参照設定を保存しない。 */
export function cleanPortConfig(type: NodeType, config: NodeConfig): NodeConfig {
  switch (type) {
    case 'llm': return { instruction: config.instruction ?? '', properties: { ...(config.properties ?? {}) } };
    case 'retrieval': return { properties: { ...(config.properties ?? {}) } };
    case 'branch': {
      const operator = config.operator ?? 'contains';
      return { operator, ...(operator === 'empty' ? {} : { value: config.value ?? '' }) };
    }
    case 'embedding': {
      const operation = config.operation ?? 'learn';
      return operation === 'learn'
        ? { operation, registerMode: config.registerMode ?? 'new', defaultSplitLength: config.defaultSplitLength ?? DEFAULT_SPLIT_LENGTH, properties: { ...(config.properties ?? {}) } }
        : { operation, properties: { ...(config.properties ?? {}) } };
    }
    case 'end': return config.fixedText == null ? {} : { fixedText: config.fixedText };
    default: return {};
  }
}

/** データ線を型・実行順序・排他条件に照らして追加する。 */
export function planPortConnection(
  nodes: import('./flowTypes').FlowNode[],
  edges: Edge[],
  link: { source: string | null; target: string | null; sourceHandle?: string | null; targetHandle?: string | null },
): import('./graphOps').ConnectionPlan {
  const source = nodes.find((n) => n.id === link.source);
  const target = nodes.find((n) => n.id === link.target);
  const outputId = portId(link.sourceHandle);
  const inputId = portId(link.targetHandle);
  if (!source || !target || outputId === null || inputId === null) {
    return { ok: false, reason: 'データ線は対応する出口と入口につないでください' };
  }
  const embedding = nodes.find((n) => n.data.nodeType === 'embedding');
  const kind = embedding?.data.config.operation ?? (embedding ? 'learn' : 'chat');
  const output = outputPorts(source.data.nodeType, kind).find((p) => p.id === outputId);
  const input = inputPorts(target.data.nodeType, kind).find((p) => p.id === inputId);
  if (!output || !input || !compatiblePorts(output, input)) {
    return { ok: false, reason: 'つなぐ入出力の種類が一致しません' };
  }
  if (target.data.nodeType === 'llm' && inputId === 'question' &&
      (source.data.nodeType !== 'start' || outputId !== 'question')) {
    return { ok: false, reason: '元の質問には、開始ノードの質問をつないでください' };
  }
  if (target.data.nodeType === 'end' && target.data.config.fixedText != null) {
    return { ok: false, reason: '決まった文を返す終了にはデータをつなげません' };
  }
  const controls = edges.filter((edge) => portId(edge.sourceHandle) === null && portId(edge.targetHandle) === null);
  let current = target.id;
  let reached = false;
  const visited = new Set<string>();
  while (!visited.has(current)) {
    visited.add(current);
    const previous = controls.find((edge) => edge.target === current);
    if (!previous) break;
    if (previous.source === source.id) {
      if (source.data.nodeType === 'branch' && previous.sourceHandle !== outputId) {
        return { ok: false, reason: '実行されない条件分岐の出口は使えません' };
      }
      reached = true;
      break;
    }
    current = previous.source;
  }
  if (!reached || source.id === target.id) return { ok: false, reason: '実行順序をつないだ後、前に動くノードから接続してください' };
  if (target.data.nodeType === 'llm' && (inputId === 'attachment' || inputId === 'documents')) {
    const conflict = inputId === 'attachment' ? 'documents' : 'attachment';
    if (edges.some((edge) => edge.target === target.id && portId(edge.targetHandle) === conflict)) {
      return { ok: false, reason: '資料を使う生成AI には添付ファイルを渡せません' };
    }
  }
  const replaced = edges.filter((edge) => edge.target === target.id && portId(edge.targetHandle) === inputId);
  const added = edgeFromGraph({ kind: 'data', source: source.id, sourceHandle: outputId, target: target.id, targetHandle: inputId });
  return { ok: true, edges: [...edges.filter((edge) => !replaced.includes(edge)), added], added, replaced: replaced.filter((edge) => edge.id !== added.id) };
}

/** 実行線を変更したとき、参照できなくなったデータ線だけを除く。 */
export function reconcilePortEdges(nodes: import('./flowTypes').FlowNode[], edges: Edge[]): { edges: Edge[]; removed: Edge[] } {
  const kept = edges.filter((edge) => portId(edge.sourceHandle) === null && portId(edge.targetHandle) === null);
  const removed: Edge[] = [];
  for (const edge of edges) {
    if (portId(edge.sourceHandle) === null && portId(edge.targetHandle) === null) continue;
    const plan = planPortConnection(nodes, kept, edge);
    if (plan.ok) kept.push(edge);
    else removed.push(edge);
  }
  return { edges: kept, removed };
}
