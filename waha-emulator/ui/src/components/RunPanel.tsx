import { useState } from 'react';

import { ApiError, runWorkflow } from '../api/client';
import type { RunResult, RunValue } from '../api/types';
import { answerOf } from '../editor/answer';
import { NODE_LABELS } from '../editor/model';

const MAX_QUESTION_LENGTH = 4000;
/** これより長い値は、たたんで見せる（長い資料・JSON で、一覧が読みにくくならないように）。 */
const LONG_VALUE_LENGTH = 200;

interface Props {
  graphId: string;
  /** 未保存の変更があるとき（動かすのは、保存済みのもの）。 */
  dirty: boolean;
}

function Value({ item }: { item: RunValue }) {
  if (item.value.length <= LONG_VALUE_LENGTH) {
    return (
      <div className="text-xs">
        <span className="font-semibold">{item.label}: </span>
        <span className="whitespace-pre-wrap break-words">{item.value}</span>
      </div>
    );
  }
  return (
    <details className="text-xs">
      <summary className="cursor-pointer">
        <span className="font-semibold">{item.label}: </span>
        {item.value.slice(0, LONG_VALUE_LENGTH)}…
      </summary>
      <pre className="whitespace-pre-wrap break-words">{item.value}</pre>
    </details>
  );
}

/** 保存したワークフローに質問を送り、ノードごとの入力・出力と、回答を見る（試し実行）。 */
export function RunPanel({ graphId, dirty }: Props) {
  const [question, setQuestion] = useState('');
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<RunResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    setRunning(true);
    setError(null);
    setResult(null);
    try {
      setResult(await runWorkflow(graphId, question));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '試し実行に失敗しました');
    } finally {
      setRunning(false);
    }
  }

  const disabled = dirty || running || question.trim() === '';
  const failure = error ?? result?.error ?? null;

  return (
    <section
      aria-label="試し実行"
      className="max-h-[45vh] space-y-2 overflow-y-auto border-t bg-white p-3 text-sm"
    >
      <div className="flex items-start gap-2">
        <textarea
          aria-label="試し実行の質問"
          value={question}
          maxLength={MAX_QUESTION_LENGTH}
          rows={2}
          placeholder="質問を入れて、「試し実行」を押す（保存したワークフローが動きます）"
          onChange={(event) => setQuestion(event.target.value)}
          className="min-w-0 flex-1 rounded border px-2 py-1"
        />
        <button
          type="button"
          disabled={disabled}
          onClick={() => void run()}
          className="rounded bg-blue-600 px-3 py-1 text-white disabled:opacity-50"
        >
          {running ? '実行中…' : '試し実行'}
        </button>
      </div>
      {dirty && (
        <p className="text-xs text-amber-700">
          未保存の変更があります。保存してから、試し実行してください。
        </p>
      )}
      {failure && (
        <p role="alert" className="text-red-600">
          {failure}
        </p>
      )}
      {result?.output != null && (
        <div>
          <div className="text-xs font-semibold text-slate-500">回答</div>
          <p aria-label="回答" className="whitespace-pre-wrap rounded border bg-slate-50 p-2">
            {answerOf(result.output)}
          </p>
          <details className="mt-1 text-xs text-slate-500">
            <summary>SecuAiGent に返す出力のすべて</summary>
            <pre className="whitespace-pre-wrap">{result.output}</pre>
          </details>
        </div>
      )}
      {result && result.steps.length > 0 && (
        <ol aria-label="ノードごとの入力と出力" className="space-y-2">
          {result.steps.map((step, index) => (
            <li
              key={`${step.nodeId}-${index}`}
              aria-label={`ステップ ${index + 1}: ${step.name}`}
              className={`rounded border p-2 ${step.error ? 'border-red-300 bg-red-50' : 'bg-slate-50'}`}
            >
              <div className="mb-1 text-xs font-semibold">
                {index + 1}. {step.name}
                <span className="ml-1 font-normal text-slate-500">（{NODE_LABELS[step.type] ?? step.type}）</span>
              </div>
              <div className="grid gap-2 md:grid-cols-2">
                <div>
                  <div className="text-[11px] font-bold text-slate-500">受け取ったもの</div>
                  {step.inputs.length === 0 && <div className="text-xs text-slate-400">なし</div>}
                  {step.inputs.map((item) => (
                    <Value key={item.label} item={item} />
                  ))}
                </div>
                <div>
                  <div className="text-[11px] font-bold text-slate-500">渡したもの</div>
                  {step.outputs.length === 0 && <div className="text-xs text-slate-400">なし</div>}
                  {step.outputs.map((item) => (
                    <Value key={item.label} item={item} />
                  ))}
                </div>
              </div>
              {step.error && <p className="mt-1 text-xs text-red-700">失敗: {step.error}</p>}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
