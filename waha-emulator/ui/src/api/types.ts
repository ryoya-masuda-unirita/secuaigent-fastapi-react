/** サーバー（waha-emulator の管理用 API）とやり取りする JSON の型。 */

/** 版 3（線を引けば、前のノードの出力が次に渡る）。この画面が、保存する形式。 */
export const GRAPH_VERSION = 3;
/** サーバーが秘密情報の代わりに返す伏せ字。送り返すと、保存済みの値を引き継ぐ。 */
export const MASK = '********';

export type NodeType = 'start' | 'llm' | 'retrieval' | 'branch' | 'embedding' | 'end';
/** 埋め込みノードで何をするか（学習・削除・同期）。 */
export type EmbeddingOperation = 'learn' | 'delete' | 'sync';
/** 学習の登録方法（新規登録・追加登録）。 */
export type RegisterMode = 'new' | 'add';
/** ワークフローの種類（埋め込みノードがなければチャット。あれば、その operation）。 */
export type WorkflowKind = 'chat' | EmbeddingOperation;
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
  /** 生成AI・検索・埋め込み: アダプターの接続（プロパティ名 → 値）。 */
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
  /** 埋め込み: 何をするか。 */
  operation?: EmbeddingOperation;
  /** 埋め込み（学習だけ）: 登録方法。 */
  registerMode?: RegisterMode;
  /** 埋め込み（学習だけ）: splitLength が空のときの分割文字数。 */
  defaultSplitLength?: number;
}

export interface GraphNodeData {
  inputs?: Record<string, { nodeId: string; portId: string }>;
  id: string;
  type: NodeType;
  name?: string;
  position: Position;
  config?: NodeConfig;
}

export interface GraphEdgeData {
  source: string;
  target: string;
  /** 版 3 は省略、版 4 は実行線とデータ線を区別する。 */
  kind?: 'control' | 'data';
  sourceHandle?: string;
  targetHandle?: string;
}

export interface GraphData {
  /** 保存先の楽観ロック用revision。新規作成前は未設定。 */
  revision?: number;
  version: number;
  id: string;
  name: string;
  serviceIds: string[];
  nodes: GraphNodeData[];
  edges: GraphEdgeData[];
}

export interface WorkflowSummary {
  id: string;
  name: string;
  serviceIds: string[];
  /** 古いエミュレーターは返さない（そのときはチャットとみなす）。 */
  kind?: WorkflowKind;
  /** 旧定義の移行に注意が必要なとき、サーバーから返される説明。 */
  migrationWarning?: string | null;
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
  /** 検索・埋め込みノードの埋め込みの VENDOR。 */
  embedding: VendorSpec[];
  /** 検索・埋め込みノードのベクトル DB（VDB_VENDOR）。 */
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
  /** 埋め込みノードのプロパティ名（古いエミュレーターは返さない）。 */
  embedding?: PropertyCandidate[];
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

/** 試し実行で送るもの。server-local から呼ばれたときと同じスロット・パラメータで渡る。 */
export interface RunInput {
  /** チャット: 質問。 */
  question?: string;
  /** チャット: 添付ファイル。 */
  attachment?: File | null;
  /** チャット: 会話履歴。 */
  history?: HistoryTurn[];
  /** 学習: 学習するファイル。 */
  file?: File | null;
  /** 学習: 分割文字数（空なら、ノードの既定）。 */
  splitLength?: string;
  /** 学習: 参照元（ファイルがないときは、このパスを読む）。 */
  filepath?: string;
  /** 同期: 何行目から何行目まで。 */
  start?: string;
  end?: string;
  /** 削除: パート ID。 */
  partIds?: string[];
  /** サービス ID がすべて末尾 * のとき、付ける接尾辞。 */
  suffix?: string;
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
  /** 呼んだことにしたサービス ID（古いエミュレーターは返さない）。 */
  serviceId?: string;
}

/** サービス ID が、どの書き方の登録に当たったか（完全一致・末尾 *・受け皿 *・登録なし）。 */
export type ResolutionSource = 'exact' | 'prefix' | 'catch-all' | 'unregistered';

/** ノード 1 つが使うモデル。秘密（API キー）は来ない。 */
export interface ModelSummary {
  node: string;
  role: string;
  vendor: string;
  model: string;
}

/** サービス ID で呼ばれたら、どのワークフロー・どのモデルで動くか。 */
export interface Resolution {
  serviceId: string;
  source: ResolutionSource;
  /** 当たった登録（例: `kb-learn-*`）。登録なしは null。 */
  pattern: string | null;
  /** 定義のある場所（例: `エディター（オンプレの DB の waha スキーマ）`）。 */
  origin: string | null;
  workflowId: string | null;
  workflowName: string | null;
  kind: WorkflowKind | null;
  models: ModelSummary[];
  /** 呼んでも動かない理由（登録なし・接尾辞が不正・種類が違うなど）。 */
  error: string | null;
  notes: string[];
}

/** 登録のあるサービス ID（書き方ごと）。 */
export interface ServiceIdList {
  /** 完全一致。 */
  services: Resolution[];
  /** 末尾 *。 */
  templates: Resolution[];
  /** 受け皿 *（0 か 1 件）。 */
  catchAll: Resolution[];
}

/** server-local から呼ばれた 1 回の実行。 */
export interface Execution {
  /** UTC の ISO 8601。 */
  at: string;
  serviceId: string;
  kind: WorkflowKind;
  source: ResolutionSource;
  pattern: string | null;
  workflowId: string | null;
  workflowName: string | null;
  /** 失敗した理由（登録なし・種類が違う）。動いたときは null。 */
  error: string | null;
}
