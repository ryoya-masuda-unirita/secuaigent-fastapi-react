import { useEffect, useRef, useState, type FormEvent } from 'react';

import type { WorkflowSummary } from '../api/types';
import { WORKFLOW_TEMPLATES, type TemplateId } from '../editor/model';
import { ChevronDownIcon, CloseIcon, PlusIcon, TrashIcon, WorkflowIcon } from './icons';

const ID_PATTERN = /^[a-z0-9_-]{1,64}$/;

export type CreateHandler = (
  id: string,
  name: string,
  serviceIds: string[],
  template: TemplateId,
) => void;

interface ListProps {
  workflows: WorkflowSummary[];
  openId: string | null;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
}

/** ワークフローの一覧（選ぶ・消す）。開けない形式は灰色で、理由を出す。 */
export function WorkflowItems({ workflows, openId, onSelect, onDelete }: ListProps) {
  function remove(target: WorkflowSummary) {
    if (window.confirm(`ワークフロー「${target.name}」を削除しますか？`)) {
      onDelete(target.id);
    }
  }

  if (workflows.length === 0) {
    return <p className="px-3 py-6 text-center text-sm text-muted">ワークフローがありません</p>;
  }
  return (
    <ul aria-label="ワークフロー一覧" className="space-y-0.5">
      {workflows.map((workflow) => (
        <li
          key={workflow.id}
          className={`group flex items-center rounded-lg ${
            workflow.id === openId ? 'bg-primary-soft' : 'hover:bg-subtle'
          }`}
        >
          {workflow.unsupported ? (
            <div className="min-w-0 flex-1 px-3 py-2 opacity-60" aria-disabled="true">
              <div className="truncate text-sm font-medium text-fg">{workflow.name}</div>
              <div className="truncate text-xs text-muted">{workflow.serviceIds.join(', ')}</div>
              <div className="text-xs text-amber-600 dark:text-amber-400">
                開けません: {workflow.unsupported}
              </div>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => onSelect(workflow.id)}
              aria-current={workflow.id === openId ? 'true' : undefined}
              className="min-w-0 flex-1 px-3 py-2 text-left"
            >
              <div className="truncate text-sm font-medium text-fg">{workflow.name}</div>
              <div className="truncate text-xs text-muted">{workflow.serviceIds.join(', ')}</div>
            </button>
          )}
          <button
            type="button"
            onClick={() => remove(workflow)}
            aria-label={`${workflow.name}を削除`}
            title="ワークフローを削除"
            className="mr-1.5 rounded-md p-1.5 text-faint opacity-0 transition group-hover:opacity-100 hover:bg-red-50 hover:text-red-600 focus-visible:opacity-100 dark:hover:bg-red-500/15"
          >
            <TrashIcon size={14} />
          </button>
        </li>
      ))}
    </ul>
  );
}

/** 新しいワークフローの入力（ID・名前・サービス ID・ひな形）。 */
export function NewWorkflowForm({
  onCreate,
  onCancel,
}: {
  onCreate: CreateHandler;
  onCancel?: () => void;
}) {
  const [id, setId] = useState('');
  const [name, setName] = useState('');
  const [serviceId, setServiceId] = useState('');
  const [template, setTemplate] = useState<TemplateId>('chat');
  const [error, setError] = useState<string | null>(null);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!ID_PATTERN.test(id)) {
      setError('ID は英小文字・数字・-・_ の 1〜64 文字にしてください');
      return;
    }
    if (!name.trim() || !serviceId.trim()) {
      setError('名前とサービス ID を入れてください');
      return;
    }
    onCreate(id, name.trim(), [serviceId.trim()], template);
  }

  const input =
    'mt-1 w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-fg focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20';
  return (
    <form onSubmit={submit} aria-label="新しいワークフロー" className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block text-sm font-medium text-fg">
          ID
          <input
            aria-label="ID"
            value={id}
            onChange={(event) => setId(event.target.value)}
            placeholder="例: qa-bedrock"
            className={input}
          />
        </label>
        <label className="block text-sm font-medium text-fg">
          名前
          <input
            aria-label="名前"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="例: 社内QA"
            className={input}
          />
        </label>
      </div>
      <label className="block text-sm font-medium text-fg">
        サービス ID
        <input
          aria-label="サービス ID"
          value={serviceId}
          onChange={(event) => setServiceId(event.target.value)}
          placeholder="例: qa-bedrock"
          className={input}
        />
        <span className="mt-1 block text-xs font-normal text-muted">
          SecuAiGent のアシスタントの「サービスID」に同じ値を入れると、このワークフローが呼ばれます
        </span>
      </label>
      <fieldset>
        <legend className="mb-2 text-sm font-medium text-fg">ひな形</legend>
        <div className="grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label="ひな形">
          {WORKFLOW_TEMPLATES.map((candidate) => (
            <button
              key={candidate.id}
              type="button"
              role="radio"
              aria-checked={template === candidate.id}
              onClick={() => setTemplate(candidate.id)}
              className={`rounded-xl border-2 p-3 text-left transition ${
                template === candidate.id
                  ? 'border-primary bg-primary-soft'
                  : 'border-line hover:border-line-strong'
              }`}
            >
              <div className="text-sm font-semibold text-fg">{candidate.label}</div>
              <div className="mt-1 text-xs leading-relaxed text-muted">{candidate.description}</div>
            </button>
          ))}
        </div>
      </fieldset>
      {error && (
        <p role="alert" className="text-sm text-red-600 dark:text-red-400">
          {error}
        </p>
      )}
      <div className="flex justify-end gap-2">
        {onCancel && (
          <button
            type="button"
            onClick={onCancel}
            className="rounded-lg px-4 py-2 text-sm font-medium text-muted hover:bg-subtle"
          >
            やめる
          </button>
        )}
        <button
          type="submit"
          className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-primary-hover"
        >
          作成
        </button>
      </div>
    </form>
  );
}

/** 新しいワークフローのダイアログ。 */
export function NewWorkflowDialog({
  onCreate,
  onClose,
}: {
  onCreate: CreateHandler;
  onClose: () => void;
}) {
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-[2px]">
      <div
        role="dialog"
        aria-modal="true"
        aria-label="新しいワークフロー"
        className="wf-pop w-full max-w-2xl rounded-2xl border border-line bg-surface p-6 shadow-2xl"
      >
        <div className="mb-5 flex items-center justify-between">
          <h2 className="text-lg font-semibold text-fg">新しいワークフロー</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="閉じる"
            className="rounded-lg p-1.5 text-muted hover:bg-subtle"
          >
            <CloseIcon size={16} />
          </button>
        </div>
        <NewWorkflowForm
          onCreate={(...args) => {
            onCreate(...args);
            onClose();
          }}
          onCancel={onClose}
        />
      </div>
    </div>
  );
}

interface PickerProps extends ListProps {
  onCreate: () => void;
}

/** 上部バーの、ワークフローの切り替え（押すと一覧が出る）。 */
export function WorkflowPicker({ workflows, openId, onSelect, onDelete, onCreate }: PickerProps) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) setOpen(false);
    };
    window.addEventListener('pointerdown', onPointerDown);
    return () => window.removeEventListener('pointerdown', onPointerDown);
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-haspopup="true"
        className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm font-medium text-muted hover:bg-subtle hover:text-fg"
      >
        <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-primary text-white">
          <WorkflowIcon size={15} />
        </span>
        ワークフロー
        <ChevronDownIcon size={14} />
      </button>
      {open && (
        <div className="wf-pop absolute top-full left-0 z-40 mt-2 w-80 rounded-xl border border-line bg-surface p-2 shadow-xl">
          <button
            type="button"
            onClick={() => {
              setOpen(false);
              onCreate();
            }}
            className="mb-1 flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-primary hover:bg-primary-soft"
          >
            <PlusIcon size={15} />
            新しいワークフロー
          </button>
          <div className="max-h-96 overflow-y-auto border-t border-line pt-1">
            <WorkflowItems
              workflows={workflows}
              openId={openId}
              onSelect={(id) => {
                setOpen(false);
                onSelect(id);
              }}
              onDelete={onDelete}
            />
          </div>
        </div>
      )}
    </div>
  );
}
