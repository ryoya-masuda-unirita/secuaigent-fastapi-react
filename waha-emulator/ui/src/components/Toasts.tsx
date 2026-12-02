import { useEffect } from 'react';

import type { Toast } from '../editor/useEditor';
import { AlertIcon, CheckIcon, CloseIcon, InfoIcon } from './icons';

/** 自動で消すまでの時間（エラーは読む時間を長めに取る）。 */
const DURATION_MS = { success: 3500, info: 5000, error: 9000 } as const;
const STYLES = {
  success: { Icon: CheckIcon, color: 'text-emerald-600 dark:text-emerald-400' },
  info: { Icon: InfoIcon, color: 'text-sky-600 dark:text-sky-400' },
  error: { Icon: AlertIcon, color: 'text-red-600 dark:text-red-400' },
} as const;

function ToastItem({
  toast,
  onDismiss,
  onShowNode,
}: {
  toast: Toast;
  onDismiss: (id: number) => void;
  onShowNode: (id: string) => void;
}) {
  useEffect(() => {
    if (toast.persistent) return;
    const timer = window.setTimeout(() => onDismiss(toast.id), DURATION_MS[toast.kind]);
    return () => window.clearTimeout(timer);
  }, [toast, onDismiss]);
  const { Icon, color } = STYLES[toast.kind];
  const firstNode = toast.nodeIds?.[0];
  return (
    <li
      role={toast.kind === 'error' ? 'alert' : 'status'}
      className={`wf-toast pointer-events-auto flex w-96 items-start gap-3 rounded-xl border bg-surface px-4 py-3 shadow-xl ${
        toast.kind === 'error' ? 'border-red-200 dark:border-red-500/40' : 'border-line'
      }`}
    >
      <Icon size={18} className={`mt-0.5 shrink-0 ${color}`} />
      <div className="min-w-0 flex-1 text-sm text-fg">
        <p className="break-words">{toast.text}</p>
        {firstNode && (
          <button
            type="button"
            onClick={() => onShowNode(firstNode)}
            className="mt-1 text-xs font-medium text-primary hover:underline"
          >
            場所を表示
          </button>
        )}
        {toast.actions && (
          <div className="mt-2 flex flex-wrap gap-2">
            {toast.actions.map((action) => (
              <button
                key={action.label}
                type="button"
                onClick={() => {
                  action.onClick();
                  onDismiss(toast.id);
                }}
                className="text-xs font-medium text-primary hover:underline"
              >
                {action.label}
              </button>
            ))}
          </div>
        )}
      </div>
      <button
        type="button"
        onClick={() => onDismiss(toast.id)}
        aria-label="通知を閉じる"
        className="rounded p-0.5 text-faint hover:text-fg"
      >
        <CloseIcon size={14} />
      </button>
    </li>
  );
}

/** 右下の通知。 */
export function Toasts({
  toasts,
  onDismiss,
  onShowNode,
}: {
  toasts: Toast[];
  onDismiss: (id: number) => void;
  onShowNode: (id: string) => void;
}) {
  return (
    <ol
      aria-label="通知"
      className="pointer-events-none fixed right-5 bottom-5 z-50 flex flex-col items-end gap-2"
    >
      {toasts.map((toast) => (
        <ToastItem key={toast.id} toast={toast} onDismiss={onDismiss} onShowNode={onShowNode} />
      ))}
    </ol>
  );
}
