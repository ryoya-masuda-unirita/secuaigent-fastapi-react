import type { Edge } from '@xyflow/react';

import { defaultConfig } from './nodeDefaults';
import { FLOW_NODE_TYPE, type FlowNode } from './flowTypes';
export { FLOW_NODE_TYPE } from './flowTypes';
export type { FlowNode, FlowNodeData } from './flowTypes';
import { cleanConfig } from './nodeConfig';
import { edgeId, makeEdge, sourceOptions } from './graphOps';
import { cleanPortConfig, edgeFromGraph, edgeToGraph } from './portGraph';
export { DEFAULT_SPLIT_LENGTH, NODE_LABELS, ECHO_PROPERTIES, OPERATION_NAMES, defaultConfig } from './nodeDefaults';

import {
  GRAPH_VERSION,
  type EmbeddingOperation,
  type GraphData,
  type GraphEdgeData,
  type GraphNodeData,
  type NodeConfig,
  type NodeType,
  type Operator,
  type RegisterMode,
  type VendorSpec,
} from '../api/types';

/** 何をするノードかの 1 行の説明（パレット・ホバー・パネルに出す）。 */
export const NODE_DESCRIPTIONS: Record<NodeType, string> = {
  start:
    'SecuAiGent から来たもの（チャットは質問・添付ファイル・会話履歴・textData、学習・削除・同期はファイルとパラメータ）を受け取り、次に渡す（1 つだけ）',
  llm: '前から来た文章と「指示」を合わせて生成AI に送り、答えを次に渡す',
  retrieval: '前から来た文章で社内文書を検索し、見つけた資料を次に渡す',
  branch: '前から来た文章を条件で調べ、「はい」「いいえ」の線に分ける（文章はそのまま渡す）',
  embedding:
    '学習先フォルダの文書を、ベクトル DB に学習・削除・同期する（開始 → 埋め込み → 終了だけで組む）',
  end: '前から来た文章を、SecuAiGent に返す回答にする（複数置ける）',
};

/** カードに出す、1 行の説明。 */
export const NODE_SUMMARIES: Record<NodeType, string> = {
  start: 'チャットの質問を受け取る',
  llm: '指示と文章を生成AI に送る',
  retrieval: '社内文書を検索して資料にする',
  branch: '条件で「はい」「いいえ」に分ける',
  embedding: '文書を学習・削除・同期する',
  end: '回答を SecuAiGent に返す',
};
/** 開始ノードを消せない理由。 */
export const START_UNDELETABLE_REASON = '開始ノードは 1 つ必要なため、消せません';

/** ノードの入力・出力の 1 項目（名前・中身の種類・説明）。 */
export interface IoItem {
  name: string;
  kind: string;
  description: string;
}

/** 開始ノードの出力（server-local から渡されるもの）。 */
export const START_OUTPUTS: readonly IoItem[] = [
  {
    name: '質問',
    kind: '文章',
    description: '利用者がチャットで入力した質問（question）。線で次のノードに渡る',
  },
  {
    name: '添付ファイル',
    kind: 'ファイル',
    description:
      'チャットで添付した先頭のファイル。接続した生成AI に渡す',
  },
  {
    name: '会話履歴',
    kind: '会話履歴（JSON）',
    description: 'これまでのやり取り。接続した生成AI に渡す',
  },
  {
    name: 'textData',
    kind: 'JSON',
    description:
      'SecuAiGent からの付加情報（ライブラリ作成・ツール・アクセストークンなど）。接続した生成AI・検索に渡す',
  },
];

/** 学習・削除・同期のワークフローで、開始ノードが受け取るもの（server-local から渡されるもの）。 */
export const START_EMBEDDING_OUTPUTS: readonly IoItem[] = [
  {
    name: 'ファイル',
    kind: 'ファイル',
    description:
      '学習するファイル、または削除するパート ID を 1 行ずつ書いたファイル（file スロット）。埋め込みが使う',
  },
  {
    name: 'パラメータ',
    kind: '文字',
    description:
      '学習の splitLength・filepath（参照元）、同期の start・end。埋め込みが使う（削除はなし）',
  },
];

export const EMBEDDING_OPERATIONS: readonly EmbeddingOperation[] = ['learn', 'sync', 'delete'];
export const REGISTER_MODE_LABELS: Record<RegisterMode, string> = {
  new: '新規登録（テーブルがなければ作る）',
  add: '追加登録（テーブルがあるときだけ）',
};
/** 埋め込みノードの、何をするかごとの出力（終了がそのまま SecuAiGent に返す）。 */
export const EMBEDDING_OUTPUTS: Record<EmbeddingOperation, readonly IoItem[]> = {
  learn: [
    {
      name: '学習の結果',
      kind: 'TSV',
      description: 'ファイル ID・パート ID の TSV（チャンクごとに 1 行）。SecuAiGent が学習の結果として読む',
    },
  ],
  sync: [
    {
      name: '同期の結果',
      kind: 'TSV',
      description: 'パス・パート ID・ファイル ID の TSV（ベクトル DB に登録済みの行）',
    },
  ],
  delete: [{ name: '削除の結果', kind: '空', description: '何も返さない（SecuAiGent は読まない）' }],
};

/** パネルの「出力」に出す、種類ごとの出力。 */
export const NODE_OUTPUTS: Record<NodeType, readonly IoItem[]> = {
  start: START_OUTPUTS,
  llm: [{ name: '答え', kind: '文章', description: '生成AI の答え。線で次のノードに渡る' }],
  retrieval: [
    { name: '資料', kind: '資料', description: '見つかった文書。後ろの生成AI が引用して答える' },
    { name: '文章', kind: '文章', description: '受け取った文章をそのまま次に渡す' },
  ],
  branch: [
    { name: 'はい', kind: '文章', description: '条件に合ったとき、受け取った文章をそのまま渡す' },
    {
      name: 'いいえ',
      kind: '文章',
      description: '条件に合わないとき、受け取った文章をそのまま渡す',
    },
  ],
  embedding: EMBEDDING_OUTPUTS.learn,
  end: [
    {
      name: '回答',
      kind: '回答の JSON',
      description: 'SecuAiGent に返す回答（answer・references など。生成AI の答えなら引用元つき）',
    },
  ],
};

export const OPERATOR_LABELS: Record<Operator, string> = {
  contains: '含む',
  equals: '等しい',
  empty: '空',
};
/** 保存済みの設定で、省略された項目に、種類ごとの既定値を入れる（サーバーは、書かれた形のまま返す）。 */
function withDefaults(type: NodeType, config: NodeConfig): NodeConfig {
  // 接続は、保存されたものだけを使う（既定の Echo を混ぜない）
  const base = defaultConfig(type);
  if (type === 'llm' || type === 'retrieval' || type === 'embedding') base.properties = {};
  return { ...base, ...config };
}

function edgeOf(edge: GraphEdgeData): Edge {
  if (edge.kind) return edgeFromGraph(edge);
  return makeEdge(edge.source, edge.target, edge.sourceHandle);
}

export function toFlow(graph: GraphData): { nodes: FlowNode[]; edges: Edge[] } {
  const nodes: FlowNode[] = graph.nodes.map((node) => ({
    id: node.id,
    type: FLOW_NODE_TYPE,
    position: { x: node.position?.x ?? 0, y: node.position?.y ?? 0 },
    deletable: node.type !== 'start',
    data: {
      nodeType: node.type,
      label: node.name ?? node.id,
      config: withDefaults(node.type, structuredClone(node.config ?? {})),
    },
  }));
  const edges = graph.edges.map(edgeOf);
  for (const node of graph.nodes) {
    for (const [input, source] of Object.entries(node.inputs ?? {})) {
      edges.push(edgeFromGraph({
        kind: 'data', source: source.nodeId, sourceHandle: source.portId,
        target: node.id, targetHandle: input,
      }));
    }
  }
  return { nodes, edges };
}

export function fromFlow(
  base: Pick<GraphData, 'id' | 'name' | 'serviceIds'> &
    Partial<Pick<GraphData, 'version' | 'revision'>>,
  nodes: FlowNode[],
  edges: Edge[],
): GraphData {
  const portEdges = base.version === 4 || base.version === 5 ? edges.map(edgeToGraph) : [];
  return {
    ...(base.revision === undefined ? {} : { revision: base.revision }),
    version: base.version ?? GRAPH_VERSION,
    id: base.id,
    name: base.name,
    serviceIds: [...base.serviceIds],
    nodes: nodes.map((node): GraphNodeData => {
      const { nodeType, label, config } = node.data;
      // 線を付け替えて前に来なくなった入力元は、保存しない（直前のノードに戻す）
      const valid = new Set(sourceOptions(nodes, edges, node.id).map((option) => option.id));
      return {
        id: node.id,
        type: nodeType,
        name: label,
        // 動かしたときの小数で、未保存の判定が揺れないよう、整数にそろえる
        position: { x: Math.round(node.position.x), y: Math.round(node.position.y) },
        ...(base.version === 5 ? {
          inputs: Object.fromEntries(portEdges.flatMap((edge) =>
            edge.kind === 'data' && edge.target === node.id && edge.targetHandle && edge.sourceHandle
              ? [[edge.targetHandle, { nodeId: edge.source, portId: edge.sourceHandle }]]
              : [],
          )),
        } : {}),
        config: base.version === 4 || base.version === 5 ? cleanPortConfig(nodeType, config) : cleanConfig(nodeType, config, valid),
      };
    }),
    edges: base.version === 5 ? portEdges.filter((edge) => edge.kind === 'control')
      : base.version === 4 ? portEdges : edges.map((edge) => ({
      source: edge.source,
      target: edge.target,
      ...(edge.sourceHandle === 'true' || edge.sourceHandle === 'false'
        ? { sourceHandle: edge.sourceHandle }
        : {}),
    })),
  };
}

/** サーバーから読んだ定義を、画面が保存するときと同じ形にそろえる（未保存の判定の基準にする）。 */
export function normalize(graph: GraphData): GraphData {
  const { nodes, edges } = toFlow(graph);
  return fromFlow(graph, nodes, edges);
}

export { WORKFLOW_TEMPLATES, RAG_CHECK_INSTRUCTION, RAG_CHECK_NG_TEXT, POLISH_DRAFT_INSTRUCTION, POLISH_INSTRUCTION, newGraph } from './templates';
export type { TemplateId } from './templates';

function sortedForCompare(graph: GraphData): GraphData {
  return {
    ...graph,
    nodes: [...graph.nodes].sort((a, b) => a.id.localeCompare(b.id)),
    edges: [...graph.edges].sort((a, b) =>
      `${a.kind ?? ''}:${edgeId(a.source, a.target, a.sourceHandle)}:${a.targetHandle ?? ''}`.localeCompare(
        `${b.kind ?? ''}:${edgeId(b.source, b.target, b.sourceHandle)}:${b.targetHandle ?? ''}`,
      ),
    ),
  };
}

export function isDirty(saved: GraphData, current: GraphData): boolean {
  return JSON.stringify(sortedForCompare(saved)) !== JSON.stringify(sortedForCompare(current));
}

export * from './graphOps';

/** メッセージの「ノード「…」」から、該当するノード（ID か名前が一致）を探す。 */
export function nodeIdsInMessage(nodes: FlowNode[], text: string): string[] {
  const found = new Set<string>();
  for (const match of text.matchAll(/ノード「([^」]+)」/g)) {
    const key = match[1];
    const hit = nodes.find((n) => n.id === key) ?? nodes.find((n) => n.data.label === key);
    if (hit) found.add(hit.id);
  }
  return [...found];
}

/**
 * VENDOR を選んだときの接続の設定。同じ群（生成AI・埋め込み・ベクトル DB）の VENDOR の欄を外してから、
 * 選んだ VENDOR の既定値と隠す値を入れる（ほかのプロパティは残す）。
 */
export function applyVendor(
  properties: Record<string, string>,
  vendorKey: string,
  vendor: VendorSpec,
  group: readonly VendorSpec[],
): Record<string, string> {
  const owned = new Set<string>();
  for (const spec of group) {
    for (const field of spec.fields) owned.add(field.name);
    for (const name of Object.keys(spec.fixed)) owned.add(name);
  }
  const next: Record<string, string> = {};
  for (const [name, value] of Object.entries(properties)) {
    if (!owned.has(name) && name !== vendorKey) next[name] = value;
  }
  next[vendorKey] = vendor.name;
  for (const field of vendor.fields) next[field.name] = field.default;
  return { ...next, ...vendor.fixed };
}

/** 書かれた VENDOR（名前でも ID でもよい。大文字小文字は問わない）に当たる候補。なければ undefined。 */
export function findVendor(
  vendors: readonly VendorSpec[],
  value: string | undefined,
): VendorSpec | undefined {
  const key = (value ?? '').trim().toLowerCase();
  if (!key) return undefined;
  return vendors.find((v) => v.name.toLowerCase() === key || v.id === key);
}

/** 接続先の欄で扱うプロパティの名前（詳細設定の一覧から外す）。VENDOR が候補に当たる群だけを対象にする。 */
export function vendorOwnedNames(
  properties: Record<string, string>,
  groups: readonly { vendorKey: string; vendors: readonly VendorSpec[] }[],
): Set<string> {
  const names = new Set<string>();
  for (const { vendorKey, vendors } of groups) {
    // 候補にない VENDOR（VertexAI など）は、詳細設定で URL などを直せるよう、何も外さない
    if (!findVendor(vendors, properties[vendorKey])) continue;
    names.add(vendorKey);
    for (const spec of vendors) {
      for (const field of spec.fields) names.add(field.name);
      for (const name of Object.keys(spec.fixed)) names.add(name);
    }
  }
  return names;
}

/** 値が `${環境変数}` の参照 1 つだけなら、その名前（でなければ null）。 */
export function envReferenceName(value: string): string | null {
  const match = /^\$\{([A-Za-z_][A-Za-z0-9_]*)\}$/.exec(value);
  return match ? match[1] : null;
}

/**
 * 生成AI に送る内容のプレビュー（実際の文章の代わりに、どこから来るかを書く）。
 * サーバーの組み立て（指示 + 空行 + 文章。元の質問を渡すときは見出しで分ける）と同じ形にする。
 */
export function promptPreview(
  instruction: string,
  inputName: string,
  includeQuestion: boolean,
): string {
  const parts: string[] = [];
  if (instruction.trim()) parts.push(instruction.trim());
  if (includeQuestion) {
    parts.push('【元の質問】\n（開始ノードの質問）', `【前のノードの出力】\n（${inputName}）`);
  } else {
    parts.push(`（${inputName}）`);
  }
  return parts.join('\n\n');
}
