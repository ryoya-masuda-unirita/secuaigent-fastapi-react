import type { EmbeddingOperation, NodeConfig, NodeType } from '../api/types';

export const NODE_LABELS: Record<NodeType, string> = {
  start: '開始',
  llm: '生成AI',
  retrieval: '検索',
  branch: '条件分岐',
  embedding: '埋め込み',
  end: '終了',
};
/** 学習の既定の分割文字数（エミュレーターの既定と同じ）。 */
export const DEFAULT_SPLIT_LENGTH = 1000;

/** VENDOR カタログが使えないときの Echo の互換値。 */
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


export const OPERATION_NAMES: Record<EmbeddingOperation, string> = {
  learn: '学習',
  delete: '削除',
  sync: '同期',
};
