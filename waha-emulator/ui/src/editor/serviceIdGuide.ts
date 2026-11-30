import type { ResolutionSource } from '../api/types';

/** SecuAiGent（クラウド）側で、サービス ID を入れる場所。 */
export interface ServiceIdPlace {
  /** 何に使うか。 */
  use: string;
  /** 画面。 */
  screen: string;
  /** 項目。 */
  field: string;
  /** クラウドの DB の列。 */
  column: string;
}

/**
 * サービス ID の入れ場所（client の画面の文言と、server の DB の列）。
 * 呼ぶ側（クラウドの DB）と呼ばれる側（エミュレーター）は別々に保存され、画面ではどちらからも相手が見えないため、ここに書く。
 */
export const SERVICE_ID_PLACES: readonly ServiceIdPlace[] = [
  {
    use: 'チャット',
    screen: 'ワークスペース管理 → アシスタント（新規作成・設定を編集）',
    field: '接続サーバー「セキュア」を選ぶと出る「サービスID」',
    column: 'assistants_endpoints.model',
  },
  {
    use: '学習',
    screen: 'ワークスペース管理 → 学習データ → 学習先フォルダ',
    field: '「学習データ学習用サービスID」',
    column: 'indexes.add',
  },
  {
    use: '同期',
    screen: 'ワークスペース管理 → 学習データ → 学習先フォルダ',
    field: '「学習データ取得用サービスID」',
    column: 'indexes.get',
  },
  {
    use: '削除',
    screen: 'ワークスペース管理 → 学習データ → 学習先フォルダ',
    field: '「学習データ削除用サービスID」',
    column: 'indexes.delete',
  },
];

/** チャットのワークフローのサービス ID の入れ場所（1 行の説明）。 */
export const CHAT_SERVICE_ID_HINT =
  'SecuAiGent の「ワークスペース管理 → アシスタント」で、接続サーバー「セキュア」を選ぶと出る「サービスID」に同じ値を入れると、このワークフローが呼ばれます';

/** 定義の種類の名前。 */
export const SOURCE_LABELS: Record<ResolutionSource, string> = {
  editor: 'エディター',
  config: '設定ファイル',
  'config-template': '設定ファイルのひな形',
  default: '既定（登録なし）',
  unsupported: '登録なし（動かない）',
};

/** エミュレーターが、サービス ID から定義を選ぶ順（上ほど優先）。 */
export const RESOLUTION_ORDER: readonly {
  source: ResolutionSource;
  text: string;
}[] = [
  {
    source: 'editor',
    text: 'この画面で保存したワークフロー（保存先はオンプレの DB か JSON。調べた結果の「定義のある場所」に出る）',
  },
  { source: 'config', text: '設定ファイル（WAHA_WORKFLOWS_FILE）の services' },
  {
    source: 'config-template',
    text: '設定ファイルのひな形（kb-learn-* など。末尾が保存先の名前）',
  },
  {
    source: 'default',
    text: 'どれにもなければ既定（設定ファイルの default。エラーにならない）',
  },
];

/** 種類ごとの色（バッジ）。 */
export const SOURCE_BADGE: Record<ResolutionSource, string> = {
  editor: 'bg-primary-soft text-primary',
  config: 'bg-sky-500/12 text-sky-700 dark:text-sky-300',
  'config-template': 'bg-violet-500/12 text-violet-700 dark:text-violet-300',
  default: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
  unsupported: 'bg-red-500/12 text-red-700 dark:text-red-300',
};

export const KIND_LABELS: Record<'chat' | 'learning' | 'sync', string> = {
  chat: 'チャット',
  learning: '学習',
  sync: '同期',
};
