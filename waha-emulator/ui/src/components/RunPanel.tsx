import { useState } from 'react';

import type { NodeType, RunResult, RunValue } from '../api/types';
import { answerOf } from '../editor/answer';
import { NODE_LABELS } from '../editor/model';
import { AlertIcon, CheckIcon, CloseIcon, PlayIcon, SpinnerIcon } from './icons';
import { NODE_STYLES, tint } from './nodeStyle';

const MAX_QUESTION_LENGTH = 4000;
/** これより長い値は、たたんで見せる（長い資料・JSON で、一覧が読みにくくならないように）。 */
const LONG_VALUE_LENGTH = 200;

interface Props {
  /** 未保存の変更があるとき（試し実行の前に保存する）。 */
  dirty: boolean;
  running: boolean;
  result: RunResult | null;
  error: string | null;
  onRun: (question: string) => void;
  onClose: () => void;
  /** 記録のノードを、キャンバスで選ぶ。 */
  onSelectNode: (id: string) => void;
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
export function RunPanel({ dirty, running, result, error, onRun, onClose, onSelectNode }: Props) {
  const [question, setQuestion] = useState('');
  const disabled = running || question.trim() === '';
  const failure = error ?? result?.error ?? null;

  return (
    <section
      aria-label="試し実行"
      className="wf-sheet flex h-[42vh] min-h-64 shrink-0 flex-col border-t border-line bg-surface shadow-[0_-8px_24px_rgba(0,0,0,0.06)]"
    >
      <div className="flex items-center gap-2 border-b border-line px-5 py-2.5">
        <PlayIcon size={14} className="text-primary" />
        <h2 className="text-sm font-semibold text-fg">試し実行</h2>
        <span className="text-xs text-muted">
          保存したワークフローに質問を送り、ノードごとの動きを見ます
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
                onRun(question);
              }
            }}
            className="w-full resize-none rounded-xl border border-line bg-subtle px-3 py-2.5 text-sm text-fg placeholder:text-faint focus:border-primary focus:bg-surface focus:outline-none"
          />
          <button
            type="button"
            disabled={disabled}
            onClick={() => onRun(question)}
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
          {result?.output != null && (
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
