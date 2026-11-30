import type { ResolutionSource, WorkflowKind } from '../api/types';

/** SecuAiGent（クラウド）側で、サービス ID を入れる場所。 */
export interface ServiceIdPlace {
  /** ワークフローの種類。 */
  kind: WorkflowKind;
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
    kind: 'chat',
    use: 'チャット',
    screen: 'ワークスペース管理 → アシスタント（新規作成・設定を編集）',
    field: '接続サーバー「セキュア」を選ぶと出る「サービスID」',
    column: 'assistants_endpoints.model',
  },
  {
    kind: 'learn',
    use: '学習',
    screen: 'ワークスペース管理 → 学習データ → 学習先フォルダ',
    field: '「学習データ学習用サービスID」',
    column: 'indexes.add',
  },
  {
    kind: 'sync',
    use: '同期',
    screen: 'ワークスペース管理 → 学習データ → 学習先フォルダ',
    field: '「学習データ取得用サービスID」',
    column: 'indexes.get',
  },
  {
    kind: 'delete',
    use: '削除',
    screen: 'ワークスペース管理 → 学習データ → 学習先フォルダ',
    field: '「学習データ削除用サービスID」',
    column: 'indexes.delete',
  },
];

/** サービス ID の書き方（新規作成・上部バーの欄の下に出す）。 */
export const SERVICE_ID_FORMS: readonly { form: string; text: string }[] = [
  { form: 'kb-learn', text: '完全一致。このサービス ID だけで呼ばれる' },
  {
    form: 'kb-learn-*',
    text: '末尾 *。kb-learn- で始まるサービス ID で呼ばれ、後ろの部分（接尾辞。英小文字・数字・_ の 1〜40 文字）が接続の値の {name} に入る（例: VDB_TABLE_NAME を docs_{name} にすると、フォルダごとに保存先が分かれる）。{name} を使うなら、サービス ID はすべて末尾 * にする',
  },
  { form: '*', text: '受け皿。ほかに当たらないチャットで呼ばれる（チャットのワークフローに 1 つだけ）' },
];

/** 種類ごとの、サービス ID の入れ場所（1 行の説明）。 */
export function serviceIdHintFor(kind: WorkflowKind): string {
  const place = SERVICE_ID_PLACES.find((p) => p.kind === kind) ?? SERVICE_ID_PLACES[0];
  return `SecuAiGent の「${place.screen}」の${place.field}に同じ値を入れると、このワークフローが呼ばれます`;
}

/** 当たり方の名前。 */
export const SOURCE_LABELS: Record<ResolutionSource, string> = {
  exact: '完全一致',
  prefix: '末尾 *',
  'catch-all': '受け皿 *',
  unregistered: '登録なし（失敗）',
};

/** エミュレーターが、サービス ID からワークフローを選ぶ順（上ほど優先）。 */
export const RESOLUTION_ORDER: readonly {
  source: ResolutionSource;
  text: string;
}[] = [
  { source: 'exact', text: 'ワークフローのサービス ID に、同じ値があるもの' },
  {
    source: 'prefix',
    text: '末尾 * のサービス ID（kb-learn-* など）の前の部分で始まるもの。重なれば前の部分が長いほう。後ろの部分が {name} に入る',
  },
  {
    source: 'catch-all',
    text: 'チャットのときだけ、受け皿（サービス ID が * だけ）のワークフロー（打ち間違いに注意）',
  },
  {
    source: 'unregistered',
    text: 'どれにも当たらなければ失敗（FAILURE）。学習・削除・同期は受け皿では動かない',
  },
];

/** 当たり方ごとの色（バッジ）。 */
export const SOURCE_BADGE: Record<ResolutionSource, string> = {
  exact: 'bg-primary-soft text-primary',
  prefix: 'bg-violet-500/12 text-violet-700 dark:text-violet-300',
  'catch-all': 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
  unregistered: 'bg-red-500/12 text-red-700 dark:text-red-300',
};

/** ワークフロー・呼び出しの種類の名前。 */
export const KIND_LABELS: Record<WorkflowKind, string> = {
  chat: 'チャット',
  learn: '学習',
  sync: '同期',
  delete: '削除',
};
