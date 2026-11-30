import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { WorkflowSummary } from '../api/types';
import { NewWorkflowForm, WorkflowItems, WorkflowPicker } from './WorkflowPicker';

const WORKFLOWS: WorkflowSummary[] = [
  { id: 'a', name: '社内QA', serviceIds: ['assistant-1', 'assistant-2'] },
  { id: 'b', name: '検索なし', serviceIds: ['plain'] },
];

function setupList(workflows = WORKFLOWS, openId: string | null = null) {
  const handlers = { onSelect: vi.fn(), onDelete: vi.fn() };
  render(<WorkflowItems workflows={workflows} openId={openId} {...handlers} />);
  return handlers;
}

function setupForm() {
  const onCreate = vi.fn();
  render(<NewWorkflowForm onCreate={onCreate} />);
  return onCreate;
}

async function fill(id: string, name: string, serviceId: string) {
  if (id) await userEvent.type(screen.getByLabelText('ID'), id);
  if (name) await userEvent.type(screen.getByLabelText('名前'), name);
  if (serviceId) await userEvent.type(screen.getByLabelText('サービス ID'), serviceId);
}

afterEach(() => vi.restoreAllMocks());

describe('WorkflowItems', () => {
  it('名前とサービス ID を一覧にする', () => {
    setupList();

    expect(screen.getByText('社内QA')).toBeInTheDocument();
    expect(screen.getByText('assistant-1, assistant-2')).toBeInTheDocument();
  });

  it('ワークフローがないときは、その旨を出す', () => {
    setupList([]);

    expect(screen.getByText('ワークフローがありません')).toBeInTheDocument();
  });

  it('選ぶと ID で通知し、開いているものを示す', async () => {
    const { onSelect } = setupList(WORKFLOWS, 'a');

    await userEvent.click(screen.getByRole('button', { name: /^検索なし\s*plain$/ }));

    expect(onSelect).toHaveBeenCalledWith('b');
    expect(screen.getByRole('button', { name: /^社内QA\s*assistant-1/ })).toHaveAttribute(
      'aria-current',
      'true',
    );
  });

  it('削除は、確認で許可したときだけ通知する', async () => {
    const confirm = vi
      .spyOn(window, 'confirm')
      .mockReturnValueOnce(false)
      .mockReturnValueOnce(true);
    const { onDelete } = setupList();
    const button = screen.getByRole('button', { name: '社内QAを削除' });

    await userEvent.click(button);
    expect(onDelete).not.toHaveBeenCalled();
    await userEvent.click(button);

    expect(confirm).toHaveBeenCalledTimes(2);
    expect(onDelete).toHaveBeenCalledWith('a');
  });

  it('開けない形式の項目は灰色で理由を出し、削除だけできる', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    const { onSelect, onDelete } = setupList([
      { id: 'old', name: '古い', serviceIds: ['old'], unsupported: '版 2 の形式です' },
    ]);

    expect(screen.getByText('開けません: 版 2 の形式です')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^古い\s*old/ })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: '古いを削除' }));

    expect(onDelete).toHaveBeenCalledWith('old');
    expect(onSelect).not.toHaveBeenCalled();
  });
});

describe('NewWorkflowForm', () => {
  it('ID・名前・サービス ID と、既定のひな形（普通のチャット）を通知する', async () => {
    const onCreate = setupForm();

    await fill('wf-new', '新しい', 'svc-new');
    await userEvent.click(screen.getByRole('button', { name: '作成' }));

    expect(onCreate).toHaveBeenCalledWith('wf-new', '新しい', ['svc-new'], 'chat');
  });

  it('選んだひな形を通知し、サービス ID の入れ先を説明する', async () => {
    const onCreate = setupForm();

    expect(
      screen.getByText(/ワークスペース管理 → アシスタント」で、接続サーバー「セキュア」/),
    ).toBeInTheDocument();
    expect(screen.getByText('assistants_endpoints.model')).toBeInTheDocument();
    await fill('wf-rag', 'RAG', 'svc');
    await userEvent.click(screen.getByRole('radio', { name: /RAG チャット/ }));
    await userEvent.click(screen.getByRole('button', { name: '作成' }));

    expect(onCreate).toHaveBeenCalledWith('wf-rag', 'RAG', ['svc'], 'rag');
  });

  it('ID の形が不正だと、作成せずに理由を出す', async () => {
    const onCreate = setupForm();

    await fill('Bad ID', 'x', 'y');
    await userEvent.click(screen.getByRole('button', { name: '作成' }));

    expect(onCreate).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent('ID は英小文字');
  });

  it('名前かサービス ID が空だと、作成しない', async () => {
    const onCreate = setupForm();

    await fill('wf-new', '', '');
    await userEvent.click(screen.getByRole('button', { name: '作成' }));

    expect(onCreate).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent('名前とサービス ID');
  });
});

describe('WorkflowPicker', () => {
  it('押すと一覧と「新しいワークフロー」が出て、選ぶと閉じる', async () => {
    const handlers = { onSelect: vi.fn(), onDelete: vi.fn(), onCreate: vi.fn() };
    render(<WorkflowPicker workflows={WORKFLOWS} openId={null} {...handlers} />);

    await userEvent.click(screen.getByRole('button', { name: /ワークフロー/ }));
    await userEvent.click(screen.getByRole('button', { name: /^社内QA\s*assistant/ }));

    expect(handlers.onSelect).toHaveBeenCalledWith('a');
    expect(screen.queryByRole('list', { name: 'ワークフロー一覧' })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /ワークフロー/ }));
    await userEvent.click(screen.getByRole('button', { name: '新しいワークフロー' }));
    expect(handlers.onCreate).toHaveBeenCalled();
  });
});
