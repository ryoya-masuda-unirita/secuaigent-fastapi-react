import { useRef, useState } from 'react';

import type {
  HistoryRole,
  HistoryTurn,
  NodeType,
  RunInput,
  RunResult,
  RunValue,
  WorkflowKind,
} from '../api/types';
import { answerOf, imageExplanationsOf } from '../editor/answer';
import {
  NODE_LABELS,
  OPERATION_NAMES,
  SUFFIX_PATTERN,
  needsSuffix,
  wildcardPrefix,
  type RunInputReceivers,
} from '../editor/model';
import {
  AlertIcon,
  CheckIcon,
  CloseIcon,
  PaperclipIcon,
  PlayIcon,
  PlusIcon,
  SpinnerIcon,
  TrashIcon,
} from './icons';
import { NODE_STYLES, tint } from './nodeStyle';

const MAX_QUESTION_LENGTH = 4000;
/** これより長い値は、たたんで見せる（長い資料・JSON で、一覧が読みにくくならないように）。 */
const LONG_VALUE_LENGTH = 200;
/** 試し実行の添付ファイルの上限（エミュレーターの RUN_ATTACHMENT_MAX_BYTES と同じ）。 */
const BYTES_PER_KB = 1024;
const MAX_ATTACHMENT_MB = 20;
const MAX_ATTACHMENT_BYTES = MAX_ATTACHMENT_MB * BYTES_PER_KB * BYTES_PER_KB;
/** 選べるファイル（移植元のチャット画面が添付できる形式と同じ）。 */
const ATTACHMENT_ACCEPT = 'image/*,.pdf,.docx,.xlsx,.pptx,.txt,.md,.csv,.xml,.html';
/** 会話履歴の件数・1 件の長さの上限（エミュレーターと同じ）。 */
const MAX_HISTORY_TURNS = 50;
const MAX_HISTORY_CONTENT_LENGTH = 4000;
const ROLE_LABELS: Record<HistoryRole, string> = { USER: 'ユーザー', ASSISTANT: 'アシスタント' };
const NO_ATTACHMENT_RECEIVER_TEXT =
  '添付ファイルを受け取る生成AI ノードがありません。生成AI の「添付ファイルを渡す」をチェックしてください（資料を使って答える生成AI には渡せません）。';
const NO_HISTORY_RECEIVER_TEXT =
  '会話履歴を受け取る生成AI ノードがありません。生成AI の「会話履歴を渡す」をチェックしてください。';
/** 学習・削除は、実際のベクトル DB を書き換える（送る前に、利用者に確かめる）。 */
export const WRITES_VECTOR_DB_TEXT =
  '学習・削除は、実際のベクトル DB を変えます（試し実行でも、登録・削除した行は残ります）。';
const CONFIRM_WRITE_TEXT = 'ベクトル DB を実際に変えます。続けますか？';
/** 学習のファイル（移植元の学習先フォルダが取り込める形式と同じ）。 */
const LEARN_ACCEPT = '.pdf,.docx,.xlsx,.pptx,.txt,.md,.csv,.xml,.html,.json';
/** TSV の 1 行（`"a"<TAB>"b"`）を、列に分ける。 */
function tsvRows(output: string): string[][] {
  return output
    .split(/\r?\n/)
    .filter((line) => line.trim() !== '')
    .map((line) => line.split('\t').map((cell) => cell.replace(/^"|"$/g, '')));
}
const TSV_HEADERS: Record<Exclude<WorkflowKind, 'chat'>, string[]> = {
  learn: ['ファイル ID', 'パート ID'],
  sync: ['パス', 'パート ID', 'ファイル ID'],
  delete: [],
};

interface Props {
  /** ワークフローの種類（チャット・学習・同期・削除）。入力欄を出し分ける。 */
  kind?: WorkflowKind;
  /** ワークフローのサービス ID（すべて末尾 * なら、接尾辞を入れる）。 */
  serviceIds?: string[];
  /** 未保存の変更があるとき（試し実行の前に保存する）。 */
  dirty: boolean;
  running: boolean;
  result: RunResult | null;
  error: string | null;
  /** 添付ファイル・会話履歴を受け取る生成AI ノードがあるか（なければ注意を出す）。 */
  receivers?: RunInputReceivers;
  onRun: (input: RunInput) => void;
  onClose: () => void;
  /** 記録のノードを、キャンバスで選ぶ。 */
  onSelectNode: (id: string) => void;
}

/** ファイルの大きさを、読みやすい単位にする。 */
function formatBytes(bytes: number): string {
  if (bytes < BYTES_PER_KB) return `${bytes} B`;
  if (bytes < BYTES_PER_KB * BYTES_PER_KB) return `${(bytes / BYTES_PER_KB).toFixed(1)} KB`;
  return `${(bytes / BYTES_PER_KB / BYTES_PER_KB).toFixed(1)} MB`;
}

const ALL_RECEIVERS: RunInputReceivers = { attachment: true, history: true };

function Notice({ children }: { children: string }) {
  return (
    <p className="flex items-start gap-2 rounded-lg border border-amber-300/60 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-400/30 dark:bg-amber-400/10 dark:text-amber-200">
      <AlertIcon size={13} className="mt-0.5 shrink-0" />
      {children}
    </p>
  );
}

/** 試し実行で送る添付ファイル（1 件）を選ぶ欄。 */
function AttachmentField({
  file,
  onChange,
  title = '添付ファイル',
  inputLabel = '試し実行の添付ファイル',
  accept = ATTACHMENT_ACCEPT,
  pickText = 'ファイルを選ぶ（画像・PDF・Office・テキスト）',
}: {
  file: File | null;
  onChange: (file: File | null) => void;
  title?: string;
  inputLabel?: string;
  accept?: string;
  pickText?: string;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [rejected, setRejected] = useState<string | null>(null);
  const select = (next: File | null) => {
    setRejected(null);
    onChange(next);
  };
  return (
    <div className="space-y-1.5">
      <div className="flex items-center gap-2">
        <span className="text-xs font-semibold text-fg">{title}</span>
        <span className="text-[11px] text-faint">1 件・{MAX_ATTACHMENT_MB} MB まで</span>
      </div>
      <input
        ref={inputRef}
        type="file"
        aria-label={inputLabel}
        accept={accept}
        className="hidden"
        onChange={(event) => {
          const picked = event.target.files?.[0] ?? null;
          // 同じファイルを選び直しても onChange が起きるよう、選んだ値を空にしておく
          event.target.value = '';
          if (!picked) return;
          // 送れないファイルは選ばず、前に選んだファイルも外す（どれが送られるか迷わないように）
          if (picked.size === 0 || picked.size > MAX_ATTACHMENT_BYTES) {
            onChange(null);
            setRejected(
              picked.size === 0
                ? `${picked.name} は空です。中身のあるファイルを選んでください`
                : `${picked.name} は ${formatBytes(picked.size)} です。${MAX_ATTACHMENT_MB} MB までのファイルを選んでください`,
            );
            return;
          }
          select(picked);
        }}
      />
      {file ? (
        <div className="flex items-center gap-2 rounded-lg border border-line bg-subtle px-3 py-2 text-xs">
          <PaperclipIcon size={13} className="shrink-0 text-primary" />
          <span aria-label={`選んだ${title}`} className="min-w-0 flex-1 truncate text-fg">
            {file.name}
            <span className="ml-1.5 text-muted">
              （{file.type || '種類不明'}、{formatBytes(file.size)}）
            </span>
          </span>
          <button
            type="button"
            onClick={() => select(null)}
            aria-label={`${title}を外す`}
            className="rounded p-1 text-muted hover:bg-surface hover:text-fg"
          >
            <CloseIcon size={12} />
          </button>
        </div>
      ) : (
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-dashed border-line-strong px-3 py-2 text-xs text-muted hover:border-primary hover:text-primary"
        >
          <PaperclipIcon size={13} />
          {pickText}
        </button>
      )}
      {rejected && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-300">
          {rejected}
        </p>
      )}
    </div>
  );
}

/** 試し実行で送る会話履歴（これより前のやり取り）を書く欄。 */
function HistoryField({
  turns,
  onChange,
}: {
  turns: HistoryTurn[];
  onChange: (turns: HistoryTurn[]) => void;
}) {
  const update = (index: number, change: Partial<HistoryTurn>) =>
    onChange(turns.map((turn, i) => (i === index ? { ...turn, ...change } : turn)));
  const nextRole: HistoryRole = turns[turns.length - 1]?.role === 'USER' ? 'ASSISTANT' : 'USER';
  return (
    // 開閉は利用者に任せる（件数に結び付けると、全部消したときに勝手に閉じる）
    <details className="group space-y-2">
      <summary className="cursor-pointer text-xs font-semibold text-fg">
        会話履歴（{turns.length} 件）
        <span className="ml-1.5 font-normal text-faint">これより前のやり取り</span>
      </summary>
      <ol aria-label="会話履歴" className="mt-2 space-y-2">
        {turns.map((turn, index) => (
          <li key={index} className="flex items-start gap-2">
            <select
              aria-label={`会話履歴 ${index + 1} の役割`}
              value={turn.role}
              onChange={(event) => update(index, { role: event.target.value as HistoryRole })}
              className="rounded-md border border-line bg-subtle px-1.5 py-1.5 text-xs text-fg"
            >
              {(Object.keys(ROLE_LABELS) as HistoryRole[]).map((role) => (
                <option key={role} value={role}>
                  {ROLE_LABELS[role]}
                </option>
              ))}
            </select>
            <textarea
              aria-label={`会話履歴 ${index + 1} の本文`}
              value={turn.content}
              rows={1}
              maxLength={MAX_HISTORY_CONTENT_LENGTH}
              onChange={(event) => update(index, { content: event.target.value })}
              className="min-w-0 flex-1 resize-y rounded-md border border-line bg-subtle px-2 py-1.5 text-xs text-fg focus:border-primary focus:outline-none"
            />
            <button
              type="button"
              onClick={() => onChange(turns.filter((_, i) => i !== index))}
              aria-label={`会話履歴 ${index + 1} を消す`}
              className="rounded p-1.5 text-muted hover:bg-subtle hover:text-red-600"
            >
              <TrashIcon size={12} />
            </button>
          </li>
        ))}
      </ol>
      <button
        type="button"
        disabled={turns.length >= MAX_HISTORY_TURNS}
        onClick={() => onChange([...turns, { role: nextRole, content: '' }])}
        className="mt-1 inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-primary hover:bg-subtle disabled:opacity-50"
      >
        <PlusIcon size={12} />
        発言を足す
      </button>
    </details>
  );
}

/** 1 行の入力欄（学習・同期のパラメータ、接尾辞）。 */
function TextField({
  label,
  value,
  placeholder,
  note,
  onChange,
}: {
  label: string;
  value: string;
  placeholder?: string;
  note?: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="block text-xs font-semibold text-fg">
      {label}
      <input
        aria-label={label}
        value={value}
        placeholder={placeholder}
        onChange={(event) => onChange(event.target.value)}
        className="mt-1 w-full rounded-lg border border-line bg-subtle px-3 py-2 font-mono text-sm font-normal text-fg placeholder:text-faint focus:border-primary focus:bg-surface focus:outline-none"
      />
      {note && <span className="mt-0.5 block text-[11px] font-normal text-muted">{note}</span>}
    </label>
  );
}

/** 学習・同期の結果（TSV）を表で見せる。削除は空。 */
function TsvResult({ kind, output }: { kind: Exclude<WorkflowKind, 'chat'>; output: string }) {
  const rows = tsvRows(output);
  const headers = TSV_HEADERS[kind];
  return (
    <div>
      <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
        <CheckIcon size={13} />
        {OPERATION_NAMES[kind]}の結果（{rows.length} 行）
      </div>
      {rows.length === 0 ? (
        <p aria-label="結果" className="text-xs text-muted">
          {kind === 'delete' ? '削除しました（返すものはありません）' : '行はありません'}
        </p>
      ) : (
        <div className="max-h-48 overflow-auto rounded-xl border border-emerald-500/30">
          <table aria-label="結果" className="w-full text-left font-mono text-[11px]">
            <thead className="bg-subtle text-muted">
              <tr>
                {headers.map((header) => (
                  <th key={header} className="px-2 py-1 font-medium">
                    {header}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={index} className="border-t border-line/60">
                  {row.map((cell, cellIndex) => (
                    <td key={cellIndex} className="px-2 py-1 break-all text-fg">
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function Value({ item }: { item: RunValue }) {
  if (item.value.length <= LONG_VALUE_LENGTH) {
    return (
      <div className="text-xs leading-relaxed">
        <span className="font-semibold text-fg">{item.label}: </span>
        <span className="break-words whitespace-pre-wrap text-muted">{item.value}</span>
      </div>
    );
  }
  return (
    <details className="text-xs leading-relaxed">
      <summary className="cursor-pointer">
        <span className="font-semibold text-fg">{item.label}: </span>
        <span className="text-muted">{item.value.slice(0, LONG_VALUE_LENGTH)}…</span>
      </summary>
      <pre className="mt-1 rounded-md bg-subtle p-2 break-words whitespace-pre-wrap text-muted">
        {item.value}
      </pre>
    </details>
  );
}

function TypeIcon({ type }: { type: NodeType }) {
  const style = NODE_STYLES[type];
  if (!style) return null;
  const { Icon, color } = style;
  return (
    <span
      className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg"
      style={{ background: tint(color), color }}
    >
      <Icon size={14} />
    </span>
  );
}

/** 下からせり出す、試し実行のパネル。質問を送り、ノードごとの入力・出力を時系列で見る。 */
export function RunPanel({
  kind = 'chat',
  serviceIds = [],
  dirty,
  running,
  result,
  error,
  receivers = ALL_RECEIVERS,
  onRun,
  onClose,
  onSelectNode,
}: Props) {
  const [question, setQuestion] = useState('');
  const [attachment, setAttachment] = useState<File | null>(null);
  const [history, setHistory] = useState<HistoryTurn[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [splitLength, setSplitLength] = useState('');
  const [filepath, setFilepath] = useState('');
  const [start, setStart] = useState('0');
  const [end, setEnd] = useState('100');
  const [partIds, setPartIds] = useState('');
  const [suffix, setSuffix] = useState('');
  const suffixNeeded = needsSuffix(serviceIds);
  const prefix = suffixNeeded ? (wildcardPrefix(serviceIds[0]) ?? '') : '';
  const suffixOk = !suffixNeeded || SUFFIX_PATTERN.test(suffix.trim());
  const partIdList = partIds
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  const ready =
    kind === 'chat'
      ? question.trim() !== ''
      : kind === 'learn'
        ? file !== null || filepath.trim() !== ''
        : kind === 'delete'
          ? partIdList.length > 0
          : start.trim() !== '' || end.trim() !== '';
  const disabled = running || !ready || !suffixOk;
  const failure = error ?? result?.error ?? null;
  const hasHistory = history.some((turn) => turn.content.trim() !== '');
  const explanations =
    kind === 'chat' && result?.output != null ? imageExplanationsOf(result.output) : [];
  const writes = kind === 'learn' || kind === 'delete';
  const submit = () => {
    if (writes && !window.confirm(CONFIRM_WRITE_TEXT)) return;
    const extra = suffixNeeded ? { suffix: suffix.trim() } : {};
    if (kind === 'chat') onRun({ question, attachment, history, ...extra });
    else if (kind === 'learn') onRun({ file, splitLength, filepath, ...extra });
    else if (kind === 'sync') onRun({ start, end, ...extra });
    else onRun({ partIds: partIdList, ...extra });
  };

  return (
    <section
      aria-label="試し実行"
      className="wf-sheet flex h-[42vh] min-h-64 shrink-0 flex-col border-t border-line bg-surface shadow-[0_-8px_24px_rgba(0,0,0,0.06)]"
    >
      <div className="flex items-center gap-2 border-b border-line px-5 py-2.5">
        <PlayIcon size={14} className="text-primary" />
        <h2 className="text-sm font-semibold text-fg">試し実行</h2>
        <span className="text-xs text-muted">
          {kind === 'chat'
            ? '保存したワークフローに質問を送り、ノードごとの動きを見ます'
            : `保存したワークフローで${OPERATION_NAMES[kind]}を動かし、結果を見ます（server-local から呼ばれたときと同じ形で渡します）`}
        </span>
        <button
          type="button"
          onClick={onClose}
          aria-label="試し実行を閉じる"
          className="ml-auto rounded-lg p-1.5 text-muted hover:bg-subtle hover:text-fg"
        >
          <CloseIcon size={15} />
        </button>
      </div>
      <div className="grid min-h-0 flex-1 grid-cols-[minmax(18rem,26rem)_1fr]">
        <div className="flex min-h-0 flex-col gap-3 overflow-y-auto border-r border-line p-5">
          {suffixNeeded && (
            <TextField
              label="接尾辞"
              value={suffix}
              placeholder="例: hr"
              note={`サービス ID ${prefix}<接尾辞> として呼びます（英小文字・数字・_ の 1〜40 文字。{name} に入ります）`}
              onChange={setSuffix}
            />
          )}
          {kind === 'chat' && (
            <>
              <textarea
                aria-label="試し実行の質問"
                value={question}
                maxLength={MAX_QUESTION_LENGTH}
                rows={3}
                placeholder="質問を入れる（例: 有給休暇は何日？）"
                onChange={(event) => setQuestion(event.target.value)}
                onKeyDown={(event) => {
                  if ((event.ctrlKey || event.metaKey) && event.key === 'Enter' && !disabled) {
                    event.preventDefault();
                    submit();
                  }
                }}
                className="w-full resize-none rounded-xl border border-line bg-subtle px-3 py-2.5 text-sm text-fg placeholder:text-faint focus:border-primary focus:bg-surface focus:outline-none"
              />
              <AttachmentField file={attachment} onChange={setAttachment} />
              {attachment && !receivers.attachment && <Notice>{NO_ATTACHMENT_RECEIVER_TEXT}</Notice>}
              <HistoryField turns={history} onChange={setHistory} />
              {hasHistory && !receivers.history && <Notice>{NO_HISTORY_RECEIVER_TEXT}</Notice>}
            </>
          )}
          {kind === 'learn' && (
            <>
              <AttachmentField
                file={file}
                onChange={setFile}
                title="学習するファイル"
                inputLabel="学習するファイル"
                accept={LEARN_ACCEPT}
                pickText="ファイルを選ぶ（file スロットに入れて渡す）"
              />
              <TextField
                label="filepath（参照元）"
                value={filepath}
                placeholder="例: /mnt/file-server/hr"
                note="ファイルを選ぶと、ベクトル DB のパスは「参照元/ファイル名」になります。選ばなければ、このパスのファイルを読みます（SOURCE_ALLOWED_DIR の中だけ）"
                onChange={setFilepath}
              />
              <TextField
                label="splitLength（分割文字数）"
                value={splitLength}
                placeholder="空なら、ノードの既定の分割文字数"
                onChange={setSplitLength}
              />
            </>
          )}
          {kind === 'sync' && (
            <div className="grid grid-cols-2 gap-2">
              <TextField label="start" value={start} onChange={setStart} />
              <TextField label="end" value={end} onChange={setEnd} />
            </div>
          )}
          {kind === 'delete' && (
            <label className="block text-xs font-semibold text-fg">
              削除するパート ID
              <textarea
                aria-label="削除するパート ID"
                value={partIds}
                rows={4}
                placeholder="1 行に 1 つ（学習の結果の「パート ID」）"
                onChange={(event) => setPartIds(event.target.value)}
                className="mt-1 w-full resize-y rounded-xl border border-line bg-subtle px-3 py-2 font-mono text-xs font-normal text-fg placeholder:text-faint focus:border-primary focus:outline-none"
              />
            </label>
          )}
          {writes && <Notice>{WRITES_VECTOR_DB_TEXT}</Notice>}
          <button
            type="button"
            disabled={disabled}
            onClick={submit}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-primary-hover disabled:opacity-50"
          >
            {running ? <SpinnerIcon size={14} className="animate-spin" /> : <PlayIcon size={13} />}
            {running ? '実行中…' : dirty ? '保存して試し実行' : '試し実行'}
          </button>
          {dirty && !running && (
            <p className="text-xs text-amber-700 dark:text-amber-300">
              未保存の変更があります。押すと、保存してから動かします。
            </p>
          )}
          {failure && (
            <p
              role="alert"
              className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700 dark:border-red-500/30 dark:bg-red-500/10 dark:text-red-300"
            >
              <AlertIcon size={15} className="mt-0.5 shrink-0" />
              {failure}
            </p>
          )}
          {result?.output != null && kind !== 'chat' && (
            <>
              <TsvResult kind={kind} output={result.output} />
              {result.serviceId && (
                <p className="text-[11px] text-muted">
                  サービス ID <code className="font-mono">{result.serviceId}</code> として動かしました
                </p>
              )}
            </>
          )}
          {result?.output != null && kind === 'chat' && (
            <div>
              <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
                <CheckIcon size={13} />
                回答
              </div>
              <p
                aria-label="回答"
                className="rounded-xl border border-emerald-500/30 bg-emerald-500/8 p-3 text-sm leading-relaxed whitespace-pre-wrap text-fg"
              >
                {answerOf(result.output)}
              </p>
              {explanations.length > 0 && (
                <div aria-label="画像説明" className="mt-2 space-y-1">
                  <div className="text-xs font-semibold text-fg">
                    画像説明（{explanations.length} 件）
                  </div>
                  {explanations.map((item, index) => (
                    <Value
                      key={`${item.sourceHint}-${index}`}
                      item={{ label: item.sourceHint || `画像 ${index + 1}`, value: item.caption }}
                    />
                  ))}
                </div>
              )}
              <details className="mt-2 text-xs text-muted">
                <summary className="cursor-pointer">SecuAiGent に返す出力のすべて</summary>
                <pre className="mt-1 rounded-md bg-subtle p-2 whitespace-pre-wrap">
                  {result.output}
                </pre>
              </details>
            </div>
          )}
        </div>
        <div className="min-h-0 overflow-y-auto p-5">
          {!result && !running && (
            <p className="pt-8 text-center text-sm text-muted">
              ここに、ノードごとに受け取ったもの・渡したものが、動いた順に出ます
            </p>
          )}
          {running && (
            <p className="flex items-center justify-center gap-2 pt-8 text-sm text-muted">
              <SpinnerIcon size={14} className="animate-spin" />
              動かしています…
            </p>
          )}
          {result && result.steps.length > 0 && (
            <ol aria-label="ノードごとの入力と出力" className="relative space-y-3">
              <span
                className="absolute top-3 bottom-3 left-[13px] w-px bg-line"
                aria-hidden="true"
              />
              {result.steps.map((step, index) => (
                <li
                  key={`${step.nodeId}-${index}`}
                  aria-label={`ステップ ${index + 1}: ${step.name}`}
                  className="relative flex gap-3"
                >
                  <TypeIcon type={step.type} />
                  <div
                    className={`min-w-0 flex-1 rounded-xl border p-3 ${
                      step.error
                        ? 'border-red-300 bg-red-50 dark:border-red-500/40 dark:bg-red-500/10'
                        : 'border-line bg-subtle'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => onSelectNode(step.nodeId)}
                      className="mb-2 flex w-full items-center gap-2 text-left text-sm"
                      title="キャンバスでこのノードを選ぶ"
                    >
                      <span className="text-xs text-faint">{index + 1}.</span>
                      <span className="font-semibold text-fg hover:underline">{step.name}</span>
                      <span className="text-xs text-muted">
                        （{NODE_LABELS[step.type] ?? step.type}）
                      </span>
                      <span
                        className={`ml-auto inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                          step.error
                            ? 'bg-red-500/15 text-red-600 dark:text-red-300'
                            : 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                        }`}
                      >
                        {step.error ? <AlertIcon size={11} /> : <CheckIcon size={11} />}
                        {step.error ? '失敗' : '成功'}
                      </span>
                    </button>
                    <div className="grid gap-3 md:grid-cols-2">
                      <div className="min-w-0 space-y-1">
                        <div className="text-[10px] font-semibold tracking-wider text-faint uppercase">
                          受け取ったもの
                        </div>
                        {step.inputs.length === 0 && <div className="text-xs text-faint">なし</div>}
                        {step.inputs.map((item) => (
                          <Value key={item.label} item={item} />
                        ))}
                      </div>
                      <div className="min-w-0 space-y-1">
                        <div className="text-[10px] font-semibold tracking-wider text-faint uppercase">
                          渡したもの
                        </div>
                        {step.outputs.length === 0 && (
                          <div className="text-xs text-faint">なし</div>
                        )}
                        {step.outputs.map((item) => (
                          <Value key={item.label} item={item} />
                        ))}
                      </div>
                    </div>
                    {step.error && (
                      <p className="mt-2 text-xs text-red-700 dark:text-red-300">
                        失敗: {step.error}
                      </p>
                    )}
                  </div>
                </li>
              ))}
            </ol>
          )}
        </div>
      </div>
    </section>
  );
}
