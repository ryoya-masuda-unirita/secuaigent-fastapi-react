import type { WorkflowSummary } from '../api/types';
import { BranchIcon, FlagIcon, PlayIcon, PlusIcon, SearchIcon, SparklesIcon } from './icons';
import { WorkflowItems } from './WorkflowPicker';

interface Props {
  workflows: WorkflowSummary[];
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
  onCreate: () => void;
}

const STEPS = [
  {
    Icon: PlusIcon,
    title: 'ひな形から作る',
    text: '普通のチャット・RAG・根拠チェック付き RAG から選ぶ',
  },
  {
    Icon: SparklesIcon,
    title: 'ノードをつなぐ',
    text: '左のパレットから置き、出口から入口へ線を引く。前の出力が次に渡る',
  },
  {
    Icon: SearchIcon,
    title: '接続先を選ぶ',
    text: 'ノードを選ぶと右に設定が出る。VENDOR を選び、API キーは環境変数で',
  },
  {
    Icon: PlayIcon,
    title: '保存して試す',
    text: '右上の「試し実行」で質問を送ると、ノードごとの動きが見える',
  },
  {
    Icon: FlagIcon,
    title: 'SecuAiGent から呼ぶ',
    text: 'アシスタントの「サービスID」に、このワークフローのサービス ID を入れる',
  },
];

/** ワークフローを開いていないときの画面（一覧と、はじめ方）。 */
export function Welcome({ workflows, onSelect, onDelete, onCreate }: Props) {
  return (
    <div className="h-full overflow-y-auto bg-canvas">
      <div className="mx-auto grid max-w-5xl gap-8 px-8 py-12 lg:grid-cols-[1fr_22rem]">
        <div>
          <div className="mb-2 inline-flex items-center gap-2 rounded-full bg-primary-soft px-3 py-1 text-xs font-medium text-primary">
            <BranchIcon size={13} />
            Waha! エミュレーター
          </div>
          <h1 className="mb-2 text-2xl font-semibold text-fg">ワークフローエディター</h1>
          <p className="mb-8 text-sm leading-relaxed text-muted">
            ノードを線でつないで、SecuAiGent の SECURE アシスタントが呼ぶワークフローを組みます。
          </p>
          <ol className="space-y-3">
            {STEPS.map(({ Icon, title, text }, index) => (
              <li key={title} className="flex gap-4 rounded-xl border border-line bg-surface p-4">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-primary-soft text-primary">
                  <Icon size={17} />
                </span>
                <div>
                  <div className="text-sm font-semibold text-fg">
                    {index + 1}. {title}
                  </div>
                  <div className="text-sm text-muted">{text}</div>
                </div>
              </li>
            ))}
          </ol>
        </div>
        <div className="self-start rounded-2xl border border-line bg-surface p-3 shadow-sm">
          <button
            type="button"
            onClick={onCreate}
            className="mb-2 flex w-full items-center justify-center gap-2 rounded-lg bg-primary px-4 py-2.5 text-sm font-medium text-white shadow-sm hover:bg-primary-hover"
          >
            <PlusIcon size={15} />
            新しいワークフロー
          </button>
          <h2 className="px-2 pt-2 pb-1 text-xs font-semibold text-muted">保存したワークフロー</h2>
          <WorkflowItems
            workflows={workflows}
            openId={null}
            onSelect={onSelect}
            onDelete={onDelete}
          />
        </div>
      </div>
    </div>
  );
}
