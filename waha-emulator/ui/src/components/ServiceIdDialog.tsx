import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';

import { listExecutions, listServiceIds, resolveServiceId } from '../api/client';
import type { Execution, Resolution, ServiceIdList } from '../api/types';
import {
  KIND_LABELS,
  RESOLUTION_ORDER,
  SERVICE_ID_PLACES,
  SOURCE_BADGE,
  SOURCE_LABELS,
} from '../editor/serviceIdGuide';
import { AlertIcon, CloseIcon, SearchIcon, SpinnerIcon } from './icons';

interface Props {
  /** 開いたときに調べるサービス ID（上部バーのチップから開いたとき）。 */
  initialServiceId?: string;
  onClose: () => void;
}

const TIME_FORMAT = new Intl.DateTimeFormat('ja-JP', {
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
});

function SourceBadge({ source }: { source: Resolution['source'] }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded-full px-2 py-0.5 text-[11px] font-semibold ${SOURCE_BADGE[source]}`}
    >
      {SOURCE_LABELS[source]}
    </span>
  );
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

/** 注意の色で出す解決結果か（受け皿で動く・登録なし・呼ぶと失敗する）。 */
function isWarning(entry: { source: Resolution['source']; error: string | null }): boolean {
  return entry.source === 'catch-all' || entry.source === 'unregistered' || entry.error !== null;
}

/** 1 つのサービス ID の解決結果（どのワークフロー・どのモデルで動くか）。 */
function ResolutionCard({ resolution }: { resolution: Resolution }) {
  const isDefault = isWarning(resolution);
  return (
    <section
      aria-label="調べた結果"
      className={`rounded-xl border p-4 ${
        isDefault ? 'border-amber-400/60 bg-amber-500/8' : 'border-line bg-surface'
      }`}
    >
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <code className="font-mono text-sm font-semibold text-fg">{resolution.serviceId}</code>
        <span className="text-xs text-muted">で呼ぶと</span>
        <SourceBadge source={resolution.source} />
        <span className="text-xs text-muted">
          {resolution.source === 'unregistered'
            ? '— 呼ぶと失敗します'
            : resolution.error
              ? 'に当たりますが、呼ぶと失敗します'
              : 'に当たり、下のワークフローで動きます'}
        </span>
      </div>
      <dl className="grid grid-cols-[6.5rem_1fr] gap-x-3 gap-y-1.5 text-xs">
        <dt className="text-muted">定義のある場所</dt>
        <dd className="break-all text-fg">{resolution.origin ?? '（なし）'}</dd>
        {resolution.pattern && (
          <>
            <dt className="text-muted">当たった登録</dt>
            <dd className="font-mono text-fg">{resolution.pattern}</dd>
          </>
        )}
        {resolution.kind && (
          <>
            <dt className="text-muted">種類</dt>
            <dd className="text-fg">{KIND_LABELS[resolution.kind]}</dd>
          </>
        )}
        {resolution.workflowName && (
          <>
            <dt className="text-muted">ワークフロー</dt>
            <dd className="text-fg">
              {resolution.workflowName}{' '}
              <span className="font-mono text-faint">（{resolution.workflowId}）</span>
            </dd>
          </>
        )}
      </dl>
      {resolution.models.length > 0 && (
        <table className="mt-3 w-full text-left text-xs" aria-label="使うモデル">
          <thead className="text-muted">
            <tr className="border-b border-line">
              <th className="py-1 pr-2 font-medium">ノード</th>
              <th className="py-1 pr-2 font-medium">用途</th>
              <th className="py-1 pr-2 font-medium">VENDOR</th>
              <th className="py-1 font-medium">MODEL_NAME</th>
            </tr>
          </thead>
          <tbody>
            {resolution.models.map((model, index) => (
              <tr key={`${model.node}-${index}`} className="border-b border-line/60 last:border-0">
                <td className="py-1.5 pr-2 text-fg">{model.node}</td>
                <td className="py-1.5 pr-2 text-muted">{model.role}</td>
                <td className="py-1.5 pr-2 font-medium text-fg">{model.vendor || '—'}</td>
                <td className="py-1.5 font-mono break-all text-fg">{model.model || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {resolution.error && (
        <p role="alert" className="mt-3 text-xs text-red-600 dark:text-red-400">
          {resolution.error}
        </p>
      )}
      {resolution.notes.map((note) => (
        <p
          key={note}
          className={`mt-3 flex gap-1.5 text-xs ${
            isDefault ? 'font-medium text-amber-700 dark:text-amber-300' : 'text-muted'
          }`}
        >
          <AlertIcon size={13} className="mt-0.5 shrink-0" />
          {note}
        </p>
      ))}
    </section>
  );
}

/** サービス ID の結びつき（SecuAiGent の入れ場所と、エミュレーターが定義を選ぶ順）。 */
function Binding() {
  return (
    <section aria-label="サービス ID の結びつき" className="grid gap-3 md:grid-cols-2">
      <div className="rounded-xl border border-line bg-subtle/60 p-3">
        <h3 className="mb-1.5 text-xs font-semibold text-fg">
          呼ぶ側: SecuAiGent（クラウド）に入れる場所
        </h3>
        <ul className="space-y-1.5 text-xs leading-relaxed text-muted">
          {SERVICE_ID_PLACES.map((place) => (
            <li key={place.use}>
              <span className="font-medium text-fg">{place.use}</span>: {place.screen} の{' '}
              {place.field}
              <span className="block font-mono text-[11px] text-faint">DB: {place.column}</span>
            </li>
          ))}
        </ul>
      </div>
      <div className="rounded-xl border border-line bg-subtle/60 p-3">
        <h3 className="mb-1.5 text-xs font-semibold text-fg">
          呼ばれる側: エミュレーターがワークフローを選ぶ順（上ほど優先）
        </h3>
        <ol className="space-y-1.5 text-xs leading-relaxed text-muted">
          {RESOLUTION_ORDER.map((item, index) => (
            <li key={item.source} className="flex gap-2">
              <span className="text-faint">{index + 1}.</span>
              <span>
                <SourceBadge source={item.source} /> {item.text}
              </span>
            </li>
          ))}
        </ol>
        <p className="mt-2 text-[11px] leading-relaxed text-faint">
          server-local は、受け取ったサービス ID を、そのまま Waha!（このエミュレーター）の
          execute に渡します。呼び出しの種類（チャット・学習・同期・削除）とワークフローの種類が違うと失敗します
        </p>
      </div>
    </section>
  );
}

/** サービス ID を調べるダイアログ（調べる・登録済みの一覧・最近の呼び出し・結びつきの説明）。 */
export function ServiceIdDialog({ initialServiceId = '', onClose }: Props) {
  const [query, setQuery] = useState(initialServiceId);
  const [resolution, setResolution] = useState<Resolution | null>(null);
  const [resolving, setResolving] = useState(Boolean(initialServiceId));
  const [resolveError, setResolveError] = useState<string | null>(null);
  const [list, setList] = useState<ServiceIdList | null>(null);
  const [executions, setExecutions] = useState<Execution[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  // 最後に頼んだ調べものの番号。応答が順不同で届いても、最後のものだけを出す
  const latestLookup = useRef(0);

  const inspect = useCallback(async (serviceId: string) => {
    const ticket = ++latestLookup.current;
    const value = serviceId.trim();
    if (!value) {
      setResolution(null);
      setResolving(false);
      setResolveError('サービス ID を入れてください');
      return;
    }
    setQuery(value);
    setResolving(true);
    setResolveError(null);
    try {
      const result = await resolveServiceId(value);
      if (ticket === latestLookup.current) setResolution(result);
    } catch (error) {
      if (ticket !== latestLookup.current) return;
      setResolution(null);
      setResolveError(errorText(error));
    } finally {
      if (ticket === latestLookup.current) setResolving(false);
    }
  }, []);

  const reload = useCallback(async () => {
    setLoadError(null);
    try {
      const [ids, recent] = await Promise.all([listServiceIds(), listExecutions()]);
      setList(ids);
      setExecutions(recent);
    } catch (error) {
      setLoadError(errorText(error));
    }
  }, []);

  // 開いたときに、一覧・最近の呼び出しと、渡されたサービス ID を読む（結果は非同期で受ける）
  useEffect(() => {
    let active = true;
    Promise.all([listServiceIds(), listExecutions()])
      .then(([ids, recent]) => {
        if (!active) return;
        setList(ids);
        setExecutions(recent);
      })
      .catch((error: unknown) => {
        if (active) setLoadError(errorText(error));
      });
    if (initialServiceId) {
      // 応答の前に一覧などで別のサービス ID を調べたら、こちらの応答は捨てる
      const ticket = ++latestLookup.current;
      const isLatest = () => active && ticket === latestLookup.current;
      resolveServiceId(initialServiceId)
        .then((result) => {
          if (isLatest()) setResolution(result);
        })
        .catch((error: unknown) => {
          if (isLatest()) setResolveError(errorText(error));
        })
        .finally(() => {
          if (isLatest()) setResolving(false);
        });
    }
    return () => {
      active = false;
    };
  }, [initialServiceId]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  function submit(event: FormEvent) {
    event.preventDefault();
    void inspect(query);
  }

  const catchAllRuns = executions?.filter((run) => run.source === 'catch-all').length ?? 0;
  const failedRuns = executions?.filter((run) => run.error !== null).length ?? 0;
  const registered = list ? [...list.services, ...list.templates, ...list.catchAll] : [];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-[2px]">
      <div
        role="dialog"
        aria-modal="true"
        aria-label="サービス ID を調べる"
        className="wf-pop flex max-h-[92vh] w-full max-w-5xl flex-col rounded-2xl border border-line bg-surface shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-line px-6 py-4">
          <div>
            <h2 className="text-lg font-semibold text-fg">サービス ID を調べる</h2>
            <p className="text-xs text-muted">
              SecuAiGent から、あるサービス ID
              で呼ばれたときに、どのワークフロー・どのモデルで動くかを確かめます
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="閉じる"
            className="rounded-lg p-1.5 text-muted hover:bg-subtle"
          >
            <CloseIcon size={16} />
          </button>
        </div>
        <div className="grid min-h-0 flex-1 gap-5 overflow-y-auto px-6 py-5 lg:grid-cols-[1fr_20rem]">
          <div className="min-w-0 space-y-4">
            <form onSubmit={submit} className="flex gap-2">
              <label className="relative min-w-0 flex-1">
                <SearchIcon
                  size={14}
                  className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-faint"
                />
                <input
                  aria-label="調べるサービス ID"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="例: onprem-chat（アシスタントのサービスID）"
                  className="w-full rounded-lg border border-line bg-surface py-2 pr-3 pl-8 font-mono text-sm text-fg focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none"
                />
              </label>
              <button
                type="submit"
                disabled={resolving}
                className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-primary-hover disabled:opacity-60"
              >
                {resolving && <SpinnerIcon size={13} className="animate-spin" />}
                調べる
              </button>
            </form>
            {resolveError && (
              <p role="alert" className="text-sm text-red-600 dark:text-red-400">
                {resolveError}
              </p>
            )}
            {resolution && <ResolutionCard resolution={resolution} />}
            <Binding />
          </div>
          <aside className="min-w-0 space-y-4">
            {loadError && (
              <p role="alert" className="text-xs text-red-600 dark:text-red-400">
                一覧を読めません: {loadError}
              </p>
            )}
            <section aria-label="登録済みのサービス ID">
              <h3 className="mb-1.5 text-xs font-semibold text-muted">登録済みのサービス ID</h3>
              <ul className="space-y-0.5">
                {registered.map((entry) => (
                  <li key={entry.serviceId}>
                    <button
                      type="button"
                      onClick={() => void inspect(entry.serviceId)}
                      title={
                        entry.source === 'prefix'
                          ? `末尾に接尾辞を付けて呼ぶ（例: ${entry.serviceId.slice(0, -1)}hr）`
                          : undefined
                      }
                      className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-subtle"
                    >
                      <code className="min-w-0 flex-1 truncate font-mono text-xs text-fg">
                        {entry.serviceId}
                      </code>
                      {entry.kind && (
                        <span className="text-[11px] text-muted">{KIND_LABELS[entry.kind]}</span>
                      )}
                      <SourceBadge source={entry.source} />
                    </button>
                  </li>
                ))}
                {list && registered.length === 0 && (
                  <li className="px-2 py-2 text-xs text-muted">
                    登録はありません（呼ばれると、すべて失敗します）
                  </li>
                )}
              </ul>
            </section>
            <section aria-label="最近の呼び出し">
              <div className="mb-1.5 flex items-center justify-between">
                <h3 className="text-xs font-semibold text-muted">
                  最近の呼び出し（server-local から）
                </h3>
                <button
                  type="button"
                  onClick={() => void reload()}
                  className="rounded-md px-2 py-0.5 text-xs text-primary hover:bg-primary-soft"
                >
                  更新
                </button>
              </div>
              {(catchAllRuns > 0 || failedRuns > 0) && (
                <p className="mb-1.5 flex gap-1.5 rounded-lg bg-amber-500/12 px-2.5 py-2 text-xs font-medium text-amber-700 dark:text-amber-300">
                  <AlertIcon size={13} className="mt-0.5 shrink-0" />
                  {[
                    failedRuns > 0 ? `${failedRuns} 回失敗しました（登録なし・種類違い）` : '',
                    catchAllRuns > 0 ? `${catchAllRuns} 回は受け皿 * で動きました` : '',
                  ]
                    .filter(Boolean)
                    .join('。')}
                </p>
              )}
              <ul className="space-y-0.5">
                {executions?.length === 0 && (
                  <li className="px-2 py-2 text-xs text-muted">まだ呼ばれていません</li>
                )}
                {executions?.map((run, index) => (
                  <li key={`${run.at}-${index}`}>
                    <button
                      type="button"
                      onClick={() => void inspect(run.serviceId)}
                      className={`w-full rounded-lg px-2 py-1.5 text-left hover:bg-subtle ${
                        isWarning(run) ? 'bg-amber-500/8' : ''
                      }`}
                    >
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[11px] text-faint">
                          {TIME_FORMAT.format(new Date(run.at))}
                        </span>
                        <code className="min-w-0 flex-1 truncate font-mono text-xs text-fg">
                          {run.serviceId || '（空）'}
                        </code>
                        <SourceBadge source={run.source} />
                      </div>
                      <div className="truncate pl-[4.25rem] text-[11px] text-muted">
                        {KIND_LABELS[run.kind]}
                        {run.workflowName ? ` ・ ${run.workflowName}` : ''}
                        {run.source === 'catch-all' ? ' ・ 受け皿で動いた' : ''}
                        {run.error ? ` ・ 失敗: ${run.error}` : ''}
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          </aside>
        </div>
      </div>
    </div>
  );
}
