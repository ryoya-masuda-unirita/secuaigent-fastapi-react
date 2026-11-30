import type { Edge, Node } from '@xyflow/react';

import {
  GRAPH_VERSION,
  type EmbeddingOperation,
  type GraphData,
  type GraphEdgeData,
  type GraphNodeData,
  type Handle,
  type NodeConfig,
  type NodeType,
  type Operator,
  type Position,
  type RegisterMode,
  type VendorSpec,
  type WorkflowKind,
} from '../api/types';

/** キャンバスのノードが持つデータ。 */
export interface FlowNodeData extends Record<string, unknown> {
  nodeType: NodeType;
  label: string;
  config: NodeConfig;
}

export type FlowNode = Node<FlowNodeData, 'workflow'>;

export const FLOW_NODE_TYPE = 'workflow';
export const NODE_LABELS: Record<NodeType, string> = {
  start: '開始',
  llm: '生成AI',
  retrieval: '検索',
  branch: '条件分岐',
  embedding: '埋め込み',
  end: '終了',
};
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
      'チャットで添付したファイル（attachmentfile）。生成AI の「添付ファイルを渡す」で使う',
  },
  {
    name: '会話履歴',
    kind: '会話履歴（JSON）',
    description: 'これまでのやり取り（history）。生成AI の「会話履歴を渡す」で使う',
  },
  {
    name: 'textData',
    kind: 'JSON',
    description:
      'SecuAiGent からの付加情報（textdata。ライブラリ作成・ツール・アクセストークンなど）。生成AI・検索にいつも自動で渡る',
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
export const OPERATION_NAMES: Record<EmbeddingOperation, string> = {
  learn: '学習',
  delete: '削除',
  sync: '同期',
};
export const REGISTER_MODE_LABELS: Record<RegisterMode, string> = {
  new: '新規登録（テーブルがなければ作る）',
  add: '追加登録（テーブルがあるときだけ）',
};
/** 学習の既定の分割文字数（エミュレーターの既定と同じ）。 */
export const DEFAULT_SPLIT_LENGTH = 1000;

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

/** パレットから足せるノード（開始は 1 つで固定）。 */
export const PALETTE_TYPES: readonly NodeType[] = ['llm', 'retrieval', 'branch', 'embedding', 'end'];
export const OPERATOR_LABELS: Record<Operator, string> = {
  contains: '含む',
  equals: '等しい',
  empty: '空',
};
export const BRANCH_HANDLES: readonly Handle[] = ['true', 'false'];
export const HANDLE_LABELS: Record<Handle, string> = { true: 'はい', false: 'いいえ' };

/** 新しく足した生成AI の接続（確認用の Echo。キーなしで動く）。接続先のプルダウンで変える。 */
export const ECHO_PROPERTIES: Readonly<Record<string, string>> = {
  VENDOR: 'Echo',
  URL: 'http://echo.invalid',
  API_KEY: 'echo',
  MODEL_NAME: 'echo',
};

/** 検索ノードの初期値。オンプレの学習と同じ Bedrock とベクトル DB を使う。 */
const DEFAULT_RETRIEVAL_PROPERTIES: Record<string, string> = {
  VENDOR: 'Bedrock',
  URL: 'https://bedrock-runtime.ap-northeast-1.amazonaws.com',
  API_KEY: '${BEDROCK_API_KEY}',
  MODEL_NAME: 'amazon.titan-embed-text-v1',
  VDB_VENDOR: 'PostgreSQL(PGVector)',
  VDB_URL: 'secuaigent-onprem-db:5432',
  VDB_USER_NAME: 'secuaigent_onprem',
  VDB_PASSWORD: '${SECUAIGENT_ONPREM_DB_PASSWORD}',
  VDB_DATABASE_NAME: 'secuaigent_onprem',
  VDB_TABLE_NAME: 'docs',
};

/** 埋め込みノードは確認用の Echo を既定にする。 */
const DEFAULT_EMBEDDING_PROPERTIES: Record<string, string> = {
  ...DEFAULT_RETRIEVAL_PROPERTIES,
  ...ECHO_PROPERTIES,
  TENANT_ID: 'tenant-default',
};

export type Check = { ok: true } | { ok: false; reason: string };

export function edgeId(source: string, target: string, handle?: string | null): string {
  return `${source}${handle ? `:${handle}` : ''}->${target}`;
}

/** 線を作る（ID は、両端と出口から決める）。 */
export function makeEdge(source: string, target: string, handle?: string | null): Edge {
  return { id: edgeId(source, target, handle), source, target, sourceHandle: handle ?? null };
}

/** ノードの種類ごとの、初期の設定。 */
export function defaultConfig(type: NodeType): NodeConfig {
  switch (type) {
    case 'llm':
      return {
        instruction: '',
        properties: { ...ECHO_PROPERTIES },
        includeQuestion: false,
        includeHistory: false,
        includeAttachment: false,
        source: null,
      };
    case 'retrieval':
      return { properties: { ...DEFAULT_RETRIEVAL_PROPERTIES }, source: null };
    case 'branch':
      return { operator: 'contains', value: '', source: null };
    case 'embedding':
      return {
        operation: 'learn',
        registerMode: 'new',
        defaultSplitLength: DEFAULT_SPLIT_LENGTH,
        properties: { ...DEFAULT_EMBEDDING_PROPERTIES },
      };
    case 'end':
      return { source: null, fixedText: null };
    default:
      return {};
  }
}

/** 入力元（source）があれば、その項目だけを返す（なければ、何も書かない）。 */
function sourceEntry(source: string | null | undefined, valid: Set<string>) {
  return source && valid.has(source) ? { source } : {};
}

/** 保存する設定を、種類ごとに、使う項目だけにする（サーバーは、余分な項目を弾く）。 */
function cleanConfig(type: NodeType, config: NodeConfig, validSources: Set<string>): NodeConfig {
  switch (type) {
    case 'llm':
      return {
        instruction: config.instruction ?? '',
        properties: { ...(config.properties ?? {}) },
        includeQuestion: config.includeQuestion ?? false,
        includeHistory: config.includeHistory ?? false,
        includeAttachment: config.includeAttachment ?? false,
        ...sourceEntry(config.source, validSources),
      };
    case 'retrieval':
      return {
        properties: { ...(config.properties ?? {}) },
        ...sourceEntry(config.source, validSources),
      };
    case 'branch': {
      const operator = config.operator ?? 'contains';
      return {
        operator,
        ...(operator === 'empty' ? {} : { value: config.value ?? '' }),
        ...sourceEntry(config.source, validSources),
      };
    }
    case 'embedding': {
      const operation = config.operation ?? 'learn';
      // 登録方法・分割文字数は学習だけ（サーバーは、学習以外で書くと 400 にする）。入力元は書けない
      return operation === 'learn'
        ? {
            operation,
            registerMode: config.registerMode ?? 'new',
            defaultSplitLength: config.defaultSplitLength ?? DEFAULT_SPLIT_LENGTH,
            properties: { ...(config.properties ?? {}) },
          }
        : { operation, properties: { ...(config.properties ?? {}) } };
    }
    case 'end':
      // 決まった文があれば、入力元は使わない（サーバーは、両方書くと 400 にする）
      if (config.fixedText !== null && config.fixedText !== undefined) {
        return { fixedText: config.fixedText };
      }
      return { ...sourceEntry(config.source, validSources) };
    default:
      return {};
  }
}

/** 保存済みの設定で、省略された項目に、種類ごとの既定値を入れる（サーバーは、書かれた形のまま返す）。 */
function withDefaults(type: NodeType, config: NodeConfig): NodeConfig {
  // 接続は、保存されたものだけを使う（既定の Echo を混ぜない）
  const base = defaultConfig(type);
  if (type === 'llm' || type === 'retrieval' || type === 'embedding') base.properties = {};
  return { ...base, ...config };
}

function edgeOf(edge: GraphEdgeData): Edge {
  return makeEdge(edge.source, edge.target, edge.sourceHandle);
}

export function toFlow(graph: GraphData): { nodes: FlowNode[]; edges: Edge[] } {
  const nodes: FlowNode[] = graph.nodes.map((node) => ({
    id: node.id,
    type: FLOW_NODE_TYPE,
    position: { x: node.position.x, y: node.position.y },
    deletable: node.type !== 'start',
    data: {
      nodeType: node.type,
      label: node.name ?? node.id,
      config: withDefaults(node.type, structuredClone(node.config ?? {})),
    },
  }));
  return { nodes, edges: graph.edges.map(edgeOf) };
}

export function fromFlow(
  base: Pick<GraphData, 'id' | 'name' | 'serviceIds'>,
  nodes: FlowNode[],
  edges: Edge[],
): GraphData {
  return {
    version: GRAPH_VERSION,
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
        config: cleanConfig(nodeType, config, valid),
      };
    }),
    edges: edges.map((edge) => ({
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

/** 新規作成で選べるひな形。 */
export type TemplateId = 'chat' | 'polish' | 'rag' | 'rag-check' | EmbeddingOperation;
export const WORKFLOW_TEMPLATES: readonly { id: TemplateId; label: string; description: string }[] =
  [
    { id: 'chat', label: '普通のチャット', description: '開始 → 生成AI → 終了' },
    {
      id: 'polish',
      label: '下書き → 推敲',
      description: '1 つ目の生成AI が下書きし、2 つ目が元の質問と見比べて直す',
    },
    { id: 'rag', label: 'RAG チャット', description: '開始 → 検索 → 生成AI（資料を引用） → 終了' },
    {
      id: 'rag-check',
      label: '根拠チェック付き RAG',
      description: '検索 → 回答 → 判定 → 条件分岐（OK なら回答、NG なら決まった文）',
    },
    {
      id: 'learn',
      label: '学習',
      description: '開始 → 埋め込み（学習） → 終了。学習先フォルダの「学習用サービスID」で呼ばれる',
    },
    {
      id: 'sync',
      label: '同期',
      description: '開始 → 埋め込み（同期） → 終了。学習先フォルダの「取得用サービスID」で呼ばれる',
    },
    {
      id: 'delete',
      label: '削除',
      description: '開始 → 埋め込み（削除） → 終了。学習先フォルダの「削除用サービスID」で呼ばれる',
    },
  ];
export const RAG_CHECK_INSTRUCTION =
  '前のノードの回答が、資料に書いてあれば OK、なければ NG とだけ答えてください';
export const RAG_CHECK_NG_TEXT = '根拠となる文書が見つからず、お答えできません';
export const POLISH_DRAFT_INSTRUCTION = '次の質問に回答してください';
export const POLISH_INSTRUCTION =
  '前のノードの下書きを、元の質問と見比べて、誤りや分かりにくいところを直した回答だけを書いてください';

function node(
  id: string,
  type: NodeType,
  name: string,
  x: number,
  y: number,
  config: NodeConfig = {},
): GraphNodeData {
  return { id, type, name, position: { x, y }, config: { ...defaultConfig(type), ...config } };
}

function chain(...ids: string[]): GraphEdgeData[] {
  return ids.slice(1).map((target, index) => ({ source: ids[index], target }));
}

function templateParts(template: TemplateId): Pick<GraphData, 'nodes' | 'edges'> {
  const start = node('start', 'start', NODE_LABELS.start, 0, 80);
  const chat = { includeHistory: true, includeAttachment: true };
  switch (template) {
    case 'polish':
      return {
        nodes: [
          start,
          node('draft', 'llm', '下書き', 360, 80, { ...chat, instruction: POLISH_DRAFT_INSTRUCTION }),
          node('polish', 'llm', '推敲', 720, 80, {
            instruction: POLISH_INSTRUCTION,
            includeQuestion: true,
          }),
          node('end', 'end', NODE_LABELS.end, 1080, 80),
        ],
        edges: chain('start', 'draft', 'polish', 'end'),
      };
    case 'rag':
      return {
        nodes: [
          start,
          node('search', 'retrieval', NODE_LABELS.retrieval, 360, 80),
          node('answer', 'llm', '回答', 720, 80, { includeHistory: true }),
          node('end', 'end', NODE_LABELS.end, 1080, 80),
        ],
        edges: chain('start', 'search', 'answer', 'end'),
      };
    case 'rag-check':
      return {
        nodes: [
          start,
          node('search', 'retrieval', NODE_LABELS.retrieval, 340, 80),
          node('answer', 'llm', '回答', 680, 80, { includeHistory: true }),
          node('judge', 'llm', '判定', 1020, 80, { instruction: RAG_CHECK_INSTRUCTION }),
          // 指示の文に OK が含まれるため、「含む」ではなく「等しい」で判定する（Echo でも NG 側に進む）
          node('check', 'branch', '判定は OK か', 1360, 80, { operator: 'equals', value: 'OK' }),
          node('end-ok', 'end', '回答する', 1700, 0, { source: 'answer' }),
          node('end-ng', 'end', '回答できない', 1700, 200, { fixedText: RAG_CHECK_NG_TEXT }),
        ],
        edges: [
          ...chain('start', 'search', 'answer', 'judge', 'check'),
          { source: 'check', target: 'end-ok', sourceHandle: 'true' },
          { source: 'check', target: 'end-ng', sourceHandle: 'false' },
        ],
      };
    case 'learn':
    case 'sync':
    case 'delete': {
      const embedding = node('embed', 'embedding', OPERATION_NAMES[template], 360, 80, {
        operation: template,
      });
      return {
        nodes: [
          start,
          // 学習以外は、登録方法・分割文字数を持たない（保存の形と同じにそろえる）
          { ...embedding, config: cleanConfig('embedding', embedding.config ?? {}, new Set()) },
          node('end', 'end', NODE_LABELS.end, 720, 80),
        ],
        edges: chain('start', 'embed', 'end'),
      };
    }
    default:
      return {
        nodes: [
          start,
          node('answer', 'llm', NODE_LABELS.llm, 360, 80, chat),
          node('end', 'end', NODE_LABELS.end, 720, 80),
        ],
        edges: chain('start', 'answer', 'end'),
      };
  }
}

/** 新しいワークフロー（ひな形から作る。既定は普通のチャット）。 */
export function newGraph(
  id: string,
  name: string,
  serviceIds: string[],
  template: TemplateId = 'chat',
): GraphData {
  return { version: GRAPH_VERSION, id, name, serviceIds, ...templateParts(template) };
}

function sortedForCompare(graph: GraphData): GraphData {
  return {
    ...graph,
    nodes: [...graph.nodes].sort((a, b) => a.id.localeCompare(b.id)),
    edges: [...graph.edges].sort((a, b) =>
      edgeId(a.source, a.target, a.sourceHandle).localeCompare(
        edgeId(b.source, b.target, b.sourceHandle),
      ),
    ),
  };
}

export function isDirty(saved: GraphData, current: GraphData): boolean {
  return JSON.stringify(sortedForCompare(saved)) !== JSON.stringify(sortedForCompare(current));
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
      if (edge.source === current && !seen.has(edge.target)) {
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
      if (edge.target === current && !seen.has(edge.source)) {
        seen.add(edge.source);
        stack.push(edge.source);
      }
    }
  }
  return seen;
}

/** 線でつながった直前のノード（入る線は 1 本まで）。 */
export function previousNode(nodes: FlowNode[], edges: Edge[], nodeId: string): FlowNode | null {
  const edge = edges.find((e) => e.target === nodeId);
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
  const removed = edges.filter((edge) => sameExit(edge) || edge.target === target.id);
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
    edges: edges.filter((e) => !removable.has(e.source) && !removable.has(e.target)),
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
