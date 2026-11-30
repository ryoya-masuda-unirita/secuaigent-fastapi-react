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

  it('移行時の警告を該当する項目に表示し、選択できる', async () => {
    const warning = '旧定義に平文の秘密があります。設定を確認してください。';
    const { onSelect } = setupList([
      { ...WORKFLOWS[0], migrationWarning: warning },
      WORKFLOWS[1],
    ]);

    expect(screen.getByText(`移行時の注意: ${warning}`)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /社内QA.*移行時の注意/ }));
    expect(onSelect).toHaveBeenCalledWith('a');
    expect(screen.getAllByText(/移行時の注意/)).toHaveLength(1);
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
      screen.getByText(/ワークスペース管理 → アシスタント（新規作成・設定を編集）」の接続サーバー「セキュア」/),
    ).toBeInTheDocument();
    expect(screen.getByText('assistants_endpoints.model')).toBeInTheDocument();
    await fill('wf-rag', 'RAG', 'svc');
    await userEvent.click(screen.getByRole('radio', { name: /RAG チャット/ }));
    await userEvent.click(screen.getByRole('button', { name: '作成' }));

    expect(onCreate).toHaveBeenCalledWith('wf-rag', 'RAG', ['svc'], 'rag');
  });

  it('学習のひな形を選ぶと、学習先フォルダの入れ場所とサービス ID の書き方を出す', async () => {
    const onCreate = setupForm();

    await fill('kb-learn', '学習', 'kb-learn-*');
    await userEvent.click(screen.getByRole('radio', { name: /^学習/ }));

    expect(screen.getByText(/「学習データ学習用サービスID」に同じ値を入れると/)).toBeInTheDocument();
    expect(screen.getByText('indexes.add')).toBeInTheDocument();
    const forms = screen.getByLabelText('サービス ID の書き方');
    expect(forms).toHaveTextContent('kb-learn-*');
    expect(forms).toHaveTextContent('受け皿');
    await userEvent.click(screen.getByRole('button', { name: '作成' }));

    expect(onCreate).toHaveBeenCalledWith('kb-learn', '学習', ['kb-learn-*'], 'learn');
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
