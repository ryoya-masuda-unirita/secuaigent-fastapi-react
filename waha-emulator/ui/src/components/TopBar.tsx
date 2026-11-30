import { useState, type KeyboardEvent, type ReactNode } from 'react';

import type { Theme } from '../theme';
import type { Busy } from '../editor/useEditor';
import {
  CheckIcon,
  CloseIcon,
  MoonIcon,
  PlayIcon,
  SaveIcon,
  SearchIcon,
  ShieldCheckIcon,
  SpinnerIcon,
  SunIcon,
} from './icons';

interface Props {
  /** 左に置く、ワークフローの切り替え。 */
  picker: ReactNode;
  /** ワークフローを開いているときだけ、名前・保存などを出す。 */
  opened: boolean;
  name: string;
  serviceIds: string[];
  dirty: boolean;
  isNew: boolean;
  busy: Busy;
  runOpen: boolean;
  theme: Theme;
  onNameChange: (name: string) => void;
  onServiceIdsChange: (serviceIds: string[]) => void;
  onValidate: () => void;
  onSave: () => void;
  onToggleRun: () => void;
  onToggleTheme: () => void;
  /** サービス ID を調べるダイアログを開く（チップから開くときは、そのサービス ID）。 */
  onInspectServiceId: (serviceId?: string) => void;
}

function SaveState({ dirty, isNew, busy }: { dirty: boolean; isNew: boolean; busy: Busy }) {
  if (busy === 'saving') {
    return (
      <span role="status" className="inline-flex items-center gap-1.5 text-xs text-muted">
        <SpinnerIcon size={12} className="animate-spin" />
        保存中…
      </span>
    );
  }
  if (dirty) {
    return (
      <span
        role="status"
        className="inline-flex items-center gap-1.5 rounded-full bg-amber-500/12 px-2.5 py-1 text-xs font-medium text-amber-700 dark:text-amber-300"
      >
        <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
        {isNew ? '未保存（新規）' : '未保存の変更あり'}
      </span>
    );
  }
  return (
    <span
      role="status"
      className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/12 px-2.5 py-1 text-xs font-medium text-emerald-700 dark:text-emerald-300"
    >
      <CheckIcon size={12} />
      保存済み
    </span>
  );
}

/** 半角を 1、それ以外（全角）を 2 と数えた幅。 */
function displayWidth(text: string): number {
  let width = 0;
  for (const char of text) width += char.charCodeAt(0) < 0x100 ? 1 : 2;
  return width;
}

const GHOST =
  'inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium text-muted transition hover:bg-subtle hover:text-fg disabled:opacity-50';

/** 上部バー。名前（その場で編集）・サービス ID・保存状態と、検証・試し実行・保存のボタン。 */
export function TopBar({
  picker,
  opened,
  name,
  serviceIds,
  dirty,
  isNew,
  busy,
  runOpen,
  theme,
  onNameChange,
  onServiceIdsChange,
  onValidate,
  onSave,
  onToggleRun,
  onToggleTheme,
  onInspectServiceId,
}: Props) {
  const [draft, setDraft] = useState('');
  const working = busy !== 'idle';

  function addServiceId() {
    const value = draft.trim();
    if (value && !serviceIds.includes(value)) {
      onServiceIdsChange([...serviceIds, value]);
    }
    setDraft('');
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Enter') {
      event.preventDefault();
      addServiceId();
    }
  }

  return (
    <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line bg-surface px-3">
      {picker}
      {opened && (
        <>
          <span className="text-faint">/</span>
          <input
            aria-label="ワークフロー名"
            value={name}
            onChange={(event) => onNameChange(event.target.value)}
            // size は半角の文字数で数えるため、全角は 2 文字分として広げる
            size={Math.max(8, Math.min(40, displayWidth(name) + 2))}
            className="min-w-0 rounded-lg border border-transparent bg-transparent px-2 py-1 text-[15px] font-semibold text-fg hover:border-line focus:border-primary focus:bg-surface focus:outline-none"
          />
          <SaveState dirty={dirty} isNew={isNew} busy={busy} />
          <div className="ml-2 flex min-w-0 items-center gap-1.5 text-xs text-muted">
            {/* 狭い幅では見出しだけ隠し、サービス ID の確認・追加・削除はいつもできるようにする */}
            <span className="hidden shrink-0 xl:inline">サービス ID</span>
            {serviceIds.map((id) => (
              <span
                key={id}
                className="inline-flex items-center gap-1 rounded-md border border-line bg-subtle py-0.5 pr-1 pl-2 font-mono text-[11px] text-fg"
              >
                <button
                  type="button"
                  onClick={() => onInspectServiceId(id)}
                  title="このサービス ID で呼ばれたときの定義・モデルを調べる"
                  className="hover:text-primary hover:underline"
                >
                  {id}
                </button>
                <button
                  type="button"
                  aria-label={`サービス ID ${id}を削除`}
                  onClick={() => onServiceIdsChange(serviceIds.filter((value) => value !== id))}
                  className="rounded p-0.5 text-faint hover:text-red-600"
                >
                  <CloseIcon size={10} />
                </button>
              </span>
            ))}
            <input
              aria-label="サービス ID を追加"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={onKeyDown}
              onBlur={addServiceId}
              placeholder="＋ 追加"
              className="w-20 rounded-md border border-dashed border-line-strong bg-transparent px-2 py-0.5 text-[11px] text-fg placeholder:text-faint focus:border-primary focus:outline-none"
            />
          </div>
        </>
      )}
      <div className="ml-auto flex items-center gap-1">
        <button
          type="button"
          onClick={() => onInspectServiceId()}
          title="サービス ID を入れる場所と、呼ばれたときに使われる定義・モデルを調べる"
          className={GHOST}
        >
          <SearchIcon size={15} />
          <span className="hidden lg:inline">サービス ID を調べる</span>
          <span className="lg:hidden">サービス ID</span>
        </button>
        <button
          type="button"
          onClick={onToggleTheme}
          aria-label={theme === 'dark' ? 'ライトにする' : 'ダークにする'}
          title={theme === 'dark' ? 'ライトにする' : 'ダークにする'}
          className="rounded-lg p-2 text-muted hover:bg-subtle hover:text-fg"
        >
          {theme === 'dark' ? <SunIcon size={17} /> : <MoonIcon size={17} />}
        </button>
        {opened && (
          <>
            <button type="button" onClick={onValidate} disabled={working} className={GHOST}>
              <ShieldCheckIcon size={15} />
              検証
            </button>
            <button
              type="button"
              onClick={onToggleRun}
              aria-pressed={runOpen}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-sm font-medium transition ${
                runOpen
                  ? 'border-primary/40 bg-primary-soft text-primary'
                  : 'border-line text-fg hover:bg-subtle'
              }`}
            >
              <PlayIcon size={14} />
              試し実行
            </button>
            <button
              type="button"
              onClick={onSave}
              disabled={working}
              title="保存（Ctrl/⌘ + S）"
              className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-white shadow-sm transition hover:bg-primary-hover disabled:opacity-60"
            >
              <SaveIcon size={15} />
              {busy === 'saving' ? '保存中…' : '保存'}
            </button>
          </>
        )}
      </div>
    </header>
  );
}
