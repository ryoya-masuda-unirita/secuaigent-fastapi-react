/** サーバー（waha-emulator の管理用 API）とやり取りする JSON の型。 */

/** 版 3（線を引けば、前のノードの出力が次に渡る）。この画面が、保存する形式。 */
export const GRAPH_VERSION = 3;
/** 版 1（鎖に固定）。開くと、版 3 に変換する（保存すると、版 3 になる）。 */
export const LEGACY_VERSION = 1;
/** サーバーが秘密情報の代わりに返す伏せ字。送り返すと、保存済みの値を引き継ぐ。 */
export const MASK = '********';

export type NodeType = 'start' | 'llm' | 'retrieval' | 'branch' | 'end';
/** 条件分岐の出口。 */
export type Handle = 'true' | 'false';
export type Operator = 'contains' | 'equals' | 'empty';

export interface Position {
  x: number;
  y: number;
}

/** ノードの設定（種類ごとに、使う項目が違う。使わない項目は、保存のときに落とす）。 */
export interface NodeConfig {
  /** 生成AI: 指示（前から来た文章と合わせて送る）。 */
  instruction?: string;
  /** 生成AI・検索: アダプターの接続（プロパティ名 → 値）。 */
  properties?: Record<string, string>;
  /** 生成AI: 元の質問も渡すか。 */
  includeQuestion?: boolean;
  /** 生成AI: 会話履歴を渡すか。 */
  includeHistory?: boolean;
  /** 生成AI: 添付ファイルを渡すか。 */
  includeAttachment?: boolean;
  /** 生成AI・検索・条件分岐・終了: 入力にするノードの ID（なければ、線でつながった前のノード）。 */
  source?: string | null;
  /** 条件分岐: 条件と値。 */
  operator?: Operator;
  value?: string;
  /** 終了: 決まった文で答える（source とは同時に使えない）。 */
  fixedText?: string | null;
}

export interface GraphNodeData {
  id: string;
  type: NodeType;
  name?: string;
  position: Position;
  config?: NodeConfig;
}

export interface GraphEdgeData {
  source: string;
  target: string;
  sourceHandle?: Handle;
}

export interface GraphData {
  version: number;
  id: string;
  name: string;
  serviceIds: string[];
  nodes: GraphNodeData[];
  edges: GraphEdgeData[];
}

/** 版 1 のノード（`generative-ai` は、版 3 の `llm` に当たる）。 */
export interface LegacyNodeData {
  id: string;
  type: 'start' | 'retrieval' | 'generative-ai' | 'end';
  name?: string;
  position: Position;
  properties?: Record<string, string>;
  outputType?: number;
}

export interface LegacyGraphData {
  version: number;
  id: string;
  name: string;
  serviceIds: string[];
  nodes: LegacyNodeData[];
  edges: { source: string; target: string }[];
}

export interface WorkflowSummary {
  id: string;
  name: string;
  serviceIds: string[];
  /** この画面で開けない形式（版 2 など）のとき、その理由。削除だけできる。 */
  unsupported?: string;
}

export interface PropertyCandidate {
  name: string;
  secret: boolean;
}

/** VENDOR ごとに出す欄。 */
export interface VendorField {
  name: string;
  label: string;
  /** VENDOR を選んだときに入れる値。 */
  default: string;
  placeholder: string;
  secret: boolean;
}

/** VENDOR の候補（出す欄と、欄を出さずに入れる値）。 */
export interface VendorSpec {
  name: string;
  /** VENDOR の ID（定義には `1` のような ID でも書ける）。 */
  id: string;
  label: string;
  fields: VendorField[];
  fixed: Record<string, string>;
}

export interface VendorCatalog {
  /** 生成AI ノードの VENDOR。 */
  generativeAi: VendorSpec[];
  /** 検索ノードの埋め込みの VENDOR。 */
  embedding: VendorSpec[];
  /** 検索ノードのベクトル DB（VDB_VENDOR）。 */
  vectorDb: VendorSpec[];
}

/** エミュレーターに設定された環境変数（名前と、値があるかだけ）。 */
export interface EnvVar {
  name: string;
  set: boolean;
}

export interface PropertyCatalog {
  generativeAi: PropertyCandidate[];
  retrieval: PropertyCandidate[];
  /** 古いエミュレーターは返さない（そのときは、プロパティを名前で書く）。 */
  vendors?: VendorCatalog;
  envVars?: EnvVar[];
}

/** 試し実行で、ノードが受け取ったもの・渡したものの 1 項目。 */
export interface RunValue {
  label: string;
  value: string;
}

/** 試し実行の、1 つのノードの記録。 */
export interface RunStep {
  nodeId: string;
  name: string;
  type: NodeType;
  inputs: RunValue[];
  outputs: RunValue[];
  error?: string;
}

/** 会話履歴の発言の役割（server-local が送る histories.json と同じ）。 */
export type HistoryRole = 'USER' | 'ASSISTANT';

/** 会話履歴の 1 件。 */
export interface HistoryTurn {
  role: HistoryRole;
  content: string;
}

/** 試し実行で送るもの。添付ファイル・会話履歴は、server-local から呼ばれたときと同じ形で渡る。 */
export interface RunInput {
  question: string;
  attachment?: File | null;
  history?: HistoryTurn[];
}

/** 生成AI の回答の画像説明（IMAGE_EXPLANATION_MODE が 1・2 のとき）。 */
export interface ImageExplanation {
  /** 1: 埋め込み画像、2: ページ全体。 */
  type: number;
  caption: string;
  sourceHint: string;
}

/** 試し実行の結果。ノードが失敗したときは、error と、そこまでの steps が入る。 */
export interface RunResult {
  output: string | null;
  error: string | null;
  steps: RunStep[];
}

/** サービス ID の定義がどこから来たか（エディター／設定ファイル／設定ファイルのひな形／既定）。 */
export type ResolutionSource = 'editor' | 'config' | 'config-template' | 'default' | 'unsupported';

/** ノード（または役割）1 つが使うモデル。秘密（API キー）は来ない。 */
export interface ModelSummary {
  node: string;
  role: string;
  vendor: string;
  model: string;
}

/** サービス ID がチャットで呼ばれたら、どの定義・どのモデルで動くか。 */
export interface Resolution {
  serviceId: string;
  source: ResolutionSource;
  /** 定義のある場所（例: `設定ファイル /app/onprem-config/workflows.json の services`）。 */
  origin: string | null;
  workflowId: string | null;
  workflowName: string | null;
  models: ModelSummary[];
  templatePrefix: string | null;
  /** エディターの保存が、設定ファイルの同じサービス ID を隠しているか。 */
  shadowsConfig: boolean;
  /** 呼んでも動かない理由（ひな形の接尾辞が不正など）。 */
  error: string | null;
  notes: string[];
}

export interface TemplateEntry {
  prefix: string;
  origin: string | null;
  models: ModelSummary[];
}

export interface ServiceIdList {
  services: Resolution[];
  templates: TemplateEntry[];
  default: Resolution;
}

/** server-local から呼ばれた 1 回の実行。 */
export interface Execution {
  /** UTC の ISO 8601。 */
  at: string;
  serviceId: string;
  kind: 'chat' | 'learning' | 'sync';
  source: ResolutionSource;
  workflowId: string | null;
  workflowName: string | null;
  origin: string | null;
}
