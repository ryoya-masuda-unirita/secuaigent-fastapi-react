import { useEffect, useState } from 'react';

import { listExecutions } from '../api/client';
import {
  EXECUTION_POLL_MS,
  GETTING_STARTED_HIDDEN_KEY,
  calledFromSecuAiGent,
  hasRealLlm,
} from '../editor/gettingStarted';
import type { WorkflowKind } from '../api/types';
import { workflowKind, type FlowNode } from '../editor/model';
import { CheckIcon, ChevronDownIcon, CloseIcon } from './icons';

interface Props {
  workflowId: string;
  nodes: FlowNode[];
  serviceIds: string[];
  dirty: boolean;
  isNew: boolean;
  /** 試し実行が、エラーなく終わったか。 */
  ranOk: boolean;
  /** 「入れる場所を見る」（サービス ID を調べるダイアログ）。 */
  onShowServiceId: (serviceId: string) => void;
  /** キャンバスが低いとき（試し実行のパネルを開いているとき）は、畳んで出す。 */
  compact?: boolean;
}

function readHidden(): boolean {
  try {
    return window.localStorage.getItem(GETTING_STARTED_HIDDEN_KEY) === '1';
  } catch {
    // プライベートウィンドウなどで読めないときは、出す（困らない側に倒す）
    return false;
  }
}

function writeHidden(): void {
  try {
    window.localStorage.setItem(GETTING_STARTED_HIDDEN_KEY, '1');
  } catch {
    // 覚えられないだけで、今は閉じる
  }
}

/** 学習先フォルダの、種類ごとのサービス ID の欄。 */
const PLACE_FIELDS: Record<WorkflowKind, string> = {
  chat: '',
  learn: '「学習データ学習用サービスID」',
  sync: '「学習データ取得用サービスID」',
  delete: '「学習データ削除用サービスID」',
};

/** ワークフローを開いた後の「はじめの手順」。済んだ項目に印を付ける。 */
export function GettingStarted({
  workflowId,
  nodes,
  serviceIds,
  dirty,
  isNew,
  ranOk,
  onShowServiceId,
  compact = false,
}: Props) {
  const [hidden, setHidden] = useState(readHidden);
  const [userCollapsed, setCollapsed] = useState(false);
  const [called, setCalled] = useState(false);
  const [pollError, setPollError] = useState<string | null>(null);
  const saved = !dirty && !isNew;

  // 保存した後は、SecuAiGent（server-local）から呼ばれたかを、最近の呼び出しで確かめる
  useEffect(() => {
    if (hidden || !saved || called) return;
    let active = true;
    const check = async () => {
      try {
        const executions = await listExecutions();
        if (!active) return;
        setPollError(null);
        if (calledFromSecuAiGent(executions, workflowId, serviceIds)) setCalled(true);
      } catch (error) {
        if (active) setPollError(error instanceof Error ? error.message : String(error));
      }
    };
    void check();
    const timer = window.setInterval(() => void check(), EXECUTION_POLL_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [hidden, saved, called, workflowId, serviceIds]);

  if (hidden) return null;
  const collapsed = userCollapsed || compact;

  const serviceId = serviceIds[0] ?? '';
  const embedding = nodes.some((node) => node.data.nodeType === 'embedding');
  const steps = [
    {
      title: embedding ? '埋め込みの接続先を選ぶ' : '生成AI の接続先を選ぶ',
      text: embedding
        ? '埋め込みノードを押し、右の「接続先」で埋め込みの VENDOR とベクトル DB を選ぶ（Echo は試し用）'
        : '生成AI ノードを押し、右の「接続先」で VENDOR を選ぶ（Echo は質問をそのまま返す試し用）',
      done: hasRealLlm(nodes),
    },
    { title: '保存する', text: '右上の「保存」（Ctrl/⌘ + S）', done: saved },
    {
      title: '試し実行で確かめる',
      text: embedding
        ? '右上の「試し実行」で、ファイル・パート ID などを送って動きを見る'
        : '右上の「試し実行」で質問を送り、ノードごとの動きを見る',
      done: ranOk,
    },
    {
      title: 'SecuAiGent から呼ぶ',
      text: embedding
        ? `学習先フォルダの${PLACE_FIELDS[workflowKind(nodes)]}に ${serviceId || '（サービス ID）'} を入れて動かす`
        : `アシスタントの「サービスID」に ${serviceId || '（サービス ID）'} を入れて質問する`,
      done: called,
    },
  ];
  const doneCount = steps.filter((step) => step.done).length;

  return (
    <section
      aria-label="はじめの手順"
      className="pointer-events-auto w-80 rounded-xl border border-line bg-surface/95 shadow-lg backdrop-blur"
    >
      <div className="flex items-center gap-2 px-3 py-2">
        <button
          type="button"
          onClick={() => setCollapsed(!collapsed)}
          aria-expanded={!collapsed}
          className="flex min-w-0 flex-1 items-center gap-2 text-left text-xs font-semibold text-fg"
        >
          <ChevronDownIcon
            size={13}
            className={`text-muted transition ${collapsed ? '-rotate-90' : ''}`}
          />
          はじめの手順
          <span className="rounded-full bg-primary-soft px-1.5 py-0.5 text-[10px] text-primary">
            {doneCount}/{steps.length}
          </span>
        </button>
        <button
          type="button"
          onClick={() => {
            writeHidden();
            setHidden(true);
          }}
          aria-label="はじめの手順を閉じる"
          title="閉じる（次からも出さない）"
          className="rounded-md p-1 text-faint hover:bg-subtle hover:text-fg"
        >
          <CloseIcon size={12} />
        </button>
      </div>
      {!collapsed && (
        <ol className="space-y-2 border-t border-line px-3 py-2.5">
          {steps.map((step, index) => (
            <li
              key={step.title}
              className="flex gap-2.5"
              aria-label={`${step.title}${step.done ? '（済み）' : ''}`}
            >
              <span
                className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[10px] font-semibold ${
                  step.done ? 'bg-emerald-500 text-white' : 'bg-subtle text-muted'
                }`}
              >
                {step.done ? <CheckIcon size={11} /> : index + 1}
              </span>
              <div className="min-w-0">
                <div
                  className={`text-xs font-medium ${step.done ? 'text-muted line-through' : 'text-fg'}`}
                >
                  {step.title}
                </div>
                {!step.done && (
                  <div className="text-[11px] leading-snug text-muted">{step.text}</div>
                )}
              </div>
            </li>
          ))}
          <li className="pt-0.5">
            <button
              type="button"
              onClick={() => onShowServiceId(serviceId)}
              className="text-[11px] font-medium text-primary hover:underline"
            >
              サービス ID を入れる場所・使われるモデルを見る →
            </button>
            {pollError && (
              <p className="text-[11px] text-amber-700 dark:text-amber-300">
                呼び出しの記録を読めません: {pollError}
              </p>
            )}
          </li>
        </ol>
      )}
    </section>
  );
}
