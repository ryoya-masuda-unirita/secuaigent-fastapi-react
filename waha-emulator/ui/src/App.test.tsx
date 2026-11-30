import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { App } from './App';
import * as api from './api/client';
import type { Resolution } from './api/types';
import { newGraph } from './editor/model';
import { CATALOG } from './test/catalog';

vi.mock('./api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./api/client')>();
  return {
    ...actual,
    listWorkflows: vi.fn(),
    getWorkflow: vi.fn(),
    createWorkflow: vi.fn(),
    updateWorkflow: vi.fn(),
    deleteWorkflow: vi.fn(),
    validateWorkflow: vi.fn(),
    getPropertyCatalog: vi.fn(),
    runWorkflow: vi.fn(),
    resolveServiceId: vi.fn(),
    listServiceIds: vi.fn(),
    listExecutions: vi.fn(),
  };
});

const mocked = vi.mocked(api);
const SAVED = newGraph('wf-1', '社内QA', ['assistant-1']);

beforeEach(() => {
  mocked.listWorkflows.mockResolvedValue([
    { id: 'wf-1', name: '社内QA', serviceIds: ['assistant-1'] },
    { id: 'wf-2', name: '別', serviceIds: ['other'] },
  ]);
  mocked.getWorkflow.mockResolvedValue(structuredClone(SAVED));
  mocked.getPropertyCatalog.mockResolvedValue(CATALOG);
  mocked.validateWorkflow.mockResolvedValue({ ok: true });
  mocked.updateWorkflow.mockImplementation((_id, graph) => Promise.resolve(graph));
  mocked.createWorkflow.mockImplementation((graph) => Promise.resolve(graph));
  mocked.listServiceIds.mockResolvedValue({ services: [], templates: [], default: resolution('') });
  mocked.listExecutions.mockResolvedValue([]);
  mocked.resolveServiceId.mockImplementation((serviceId) =>
    Promise.resolve({ ...resolution(serviceId), source: 'editor', workflowName: '社内QA' }),
  );
});

/** サービス ID の解決結果（既定）。 */
function resolution(serviceId: string): Resolution {
  return {
    serviceId,
    source: 'default',
    origin: 'LLM_PROVIDER=echo（設定ファイルなし）',
    workflowId: null,
    workflowName: null,
    models: [],
    templatePrefix: null,
    shadowsConfig: false,
    error: null,
    notes: [],
  };
}

afterEach(() => {
  vi.clearAllMocks();
  vi.restoreAllMocks();
  document.documentElement.classList.remove('dark');
  window.localStorage.clear();
});

async function openFirst() {
  await userEvent.click(await screen.findByRole('button', { name: /^社内QA\s*assistant-1/ }));
  await screen.findByLabelText('ワークフロー名');
}

/** 上部バーの「ワークフロー」を押して、一覧から選ぶ。 */
async function pickFromBar(name: RegExp) {
  await userEvent.click(screen.getByRole('button', { name: /^ワークフロー$/ }));
  await userEvent.click(screen.getByRole('button', { name }));
}

const saveState = () => screen.getByText(/保存済み|未保存/, { selector: 'span' });

describe('App', () => {
  it('はじめは、使い方と一覧を出し、選ぶと開く', async () => {
    render(<App />);
    expect(await screen.findByText(/ノードをつなぐ/)).toBeInTheDocument();

    await openFirst();

    expect(mocked.getWorkflow).toHaveBeenCalledWith('wf-1');
    expect(screen.getByLabelText('ワークフロー名')).toHaveValue('社内QA');
    expect(screen.getByRole('button', { name: 'assistant-1' })).toBeInTheDocument();
    expect(saveState()).toHaveTextContent('保存済み');
    expect(screen.getByRole('complementary', { name: 'ノードのパレット' })).toBeInTheDocument();
  });

  it('名前を変えると未保存になり、保存で、検証してから更新する', async () => {
    render(<App />);
    await openFirst();

    await userEvent.type(screen.getByLabelText('ワークフロー名'), '（改）');
    expect(saveState()).toHaveTextContent('未保存の変更あり');
    await userEvent.click(screen.getByRole('button', { name: '保存' }));

    await screen.findByText('保存しました');
    expect(mocked.validateWorkflow).toHaveBeenCalledOnce();
    expect(mocked.updateWorkflow).toHaveBeenCalledWith(
      'wf-1',
      expect.objectContaining({ id: 'wf-1', name: '社内QA（改）' }),
    );
    expect(mocked.createWorkflow).not.toHaveBeenCalled();
    expect(saveState()).toHaveTextContent('保存済み');
  });

  it('Ctrl+S を続けて押しても、保存の要求は 1 回だけ送る', async () => {
    let finish: (graph: typeof SAVED) => void = () => {};
    mocked.updateWorkflow.mockImplementation(
      () => new Promise((resolve) => (finish = resolve as typeof finish)),
    );
    render(<App />);
    await openFirst();
    await userEvent.type(screen.getByLabelText('ワークフロー名'), 'x');

    await userEvent.keyboard('{Control>}s{/Control}');
    await userEvent.keyboard('{Control>}s{/Control}');
    await waitFor(() => expect(mocked.updateWorkflow).toHaveBeenCalledTimes(1));
    finish({ ...SAVED, name: '社内QAx' });

    await screen.findByText('保存しました');
    expect(mocked.updateWorkflow).toHaveBeenCalledTimes(1);
  });

  it('版 2 のワークフローは開かず、対応していない理由と作り直しの案内を出す', async () => {
    mocked.getWorkflow.mockResolvedValue({ ...structuredClone(SAVED), version: 2 } as never);
    render(<App />);

    await userEvent.click(await screen.findByRole('button', { name: /^社内QA\s*assistant-1/ }));

    expect(await screen.findByRole('alert')).toHaveTextContent('version: 2');
    expect(screen.getByRole('alert')).toHaveTextContent('作り直してください');
    expect(screen.queryByLabelText('ワークフロー名')).not.toBeInTheDocument();
  });

  it('版 1 のワークフローは、版 3 に変換して開き、未保存にする', async () => {
    mocked.getWorkflow.mockResolvedValue({
      version: 1,
      id: 'wf-1',
      name: '社内QA',
      serviceIds: ['assistant-1'],
      nodes: [
        { id: 'start', type: 'start', position: { x: 0, y: 0 } },
        { id: 'gen', type: 'generative-ai', position: { x: 1, y: 0 }, properties: {} },
        { id: 'end', type: 'end', position: { x: 2, y: 0 } },
      ],
      edges: [
        { source: 'start', target: 'gen' },
        { source: 'gen', target: 'end' },
      ],
    } as never);
    render(<App />);

    await userEvent.click(await screen.findByRole('button', { name: /^社内QA\s*assistant-1/ }));

    expect(
      await screen.findByText(/版 3（線を引けば値が流れる形）に変換して開きました/),
    ).toBeInTheDocument();
    expect(saveState()).toHaveTextContent('未保存の変更あり');
  });

  it('検証が失敗したら、理由を通知し、保存しない。理由のノードを赤くし、場所を示せる', async () => {
    mocked.validateWorkflow.mockRejectedValue(
      new api.ApiError(400, 'ノード「answer」: API_KEY: 環境変数 X が設定されていません'),
    );
    render(<App />);
    await openFirst();
    await userEvent.type(screen.getByLabelText('ワークフロー名'), 'x');

    await userEvent.click(screen.getByRole('button', { name: '保存' }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('環境変数 X が設定されていません');
    expect(mocked.updateWorkflow).not.toHaveBeenCalled();
    expect(screen.getByLabelText('ワークフロー名')).toHaveValue('社内QAx');
    await waitFor(() =>
      expect(document.querySelector('[data-node-id="answer"]')).toHaveAttribute(
        'data-status',
        'error',
      ),
    );
    await userEvent.click(within(alert).getByRole('button', { name: '場所を表示' }));
    expect(await screen.findByRole('complementary', { name: 'プロパティ' })).toHaveTextContent(
      '生成AIノード',
    );
  });

  it('サービス ID の重複（409）の理由を出す', async () => {
    mocked.updateWorkflow.mockRejectedValue(new api.ApiError(409, 'サービス ID は使われています'));
    render(<App />);
    await openFirst();
    await userEvent.type(screen.getByLabelText('ワークフロー名'), 'x');

    await userEvent.click(screen.getByRole('button', { name: '保存' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('サービス ID は使われています');
  });

  it('検証ボタンで、保存せずに検証だけする', async () => {
    render(<App />);
    await openFirst();

    await userEvent.click(screen.getByRole('button', { name: '検証' }));

    await screen.findByText(/検証しました/);
    expect(mocked.updateWorkflow).not.toHaveBeenCalled();
  });

  it('新規作成は、ひな形を選んで開き、保存したときに作成の API を呼ぶ', async () => {
    render(<App />);
    await userEvent.click(await screen.findByRole('button', { name: '新しいワークフロー' }));
    const dialog = screen.getByRole('dialog', { name: '新しいワークフロー' });
    await userEvent.type(within(dialog).getByLabelText('ID'), 'wf-rag');
    await userEvent.type(within(dialog).getByLabelText('名前'), 'RAG');
    await userEvent.type(within(dialog).getByLabelText('サービス ID'), 'svc-rag');
    await userEvent.click(within(dialog).getByRole('radio', { name: /根拠チェック付き RAG/ }));
    await userEvent.click(within(dialog).getByRole('button', { name: '作成' }));

    expect(mocked.createWorkflow).not.toHaveBeenCalled();
    expect(saveState()).toHaveTextContent('未保存（新規）');
    await userEvent.click(screen.getByRole('button', { name: '保存' }));

    await screen.findByText('保存しました');
    const created = mocked.createWorkflow.mock.calls[0][0];
    expect(created).toEqual(
      expect.objectContaining({ id: 'wf-rag', name: 'RAG', serviceIds: ['svc-rag'], version: 3 }),
    );
    expect(created.nodes.map((n) => n.type)).toEqual([
      'start',
      'retrieval',
      'llm',
      'llm',
      'branch',
      'end',
      'end',
    ]);
  });

  it('開けない形式（unsupported）の項目は、開くボタンを出さず、理由を出す', async () => {
    mocked.listWorkflows.mockResolvedValue([
      { id: 'old', name: '古い', serviceIds: ['old'], unsupported: '版 2 の形式です' },
    ]);
    render(<App />);

    expect(await screen.findByText(/開けません: 版 2 の形式です/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^古い\s*old/ })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: '古いを削除' })).toBeInTheDocument();
  });

  it('未保存のまま別のワークフローを選ぶと確認し、断れば移動しない', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    render(<App />);
    await openFirst();
    await userEvent.type(screen.getByLabelText('ワークフロー名'), 'x');

    await pickFromBar(/^別\s*other/);

    expect(confirm).toHaveBeenCalledOnce();
    expect(mocked.getWorkflow).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText('ワークフロー名')).toHaveValue('社内QAx');
  });

  it('削除すると、API を呼んで、開いていれば閉じる', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    mocked.deleteWorkflow.mockResolvedValue(undefined);
    render(<App />);
    await openFirst();

    await userEvent.click(screen.getByRole('button', { name: /^ワークフロー$/ }));
    await userEvent.click(screen.getByRole('button', { name: '社内QAを削除' }));

    await waitFor(() => expect(mocked.deleteWorkflow).toHaveBeenCalledWith('wf-1'));
    await waitFor(() => expect(screen.queryByLabelText('ワークフロー名')).not.toBeInTheDocument());
  });

  it('エミュレーターに接続できないとき、一覧の取得の失敗を出す', async () => {
    mocked.listWorkflows.mockRejectedValue(new api.ApiError(0, 'エミュレーターに接続できません'));
    render(<App />);

    expect(await screen.findByRole('alert')).toHaveTextContent('エミュレーターに接続できません');
  });

  it('テーマを切り替えると、ダークになり、選んだものを覚える', async () => {
    render(<App />);

    await userEvent.click(await screen.findByRole('button', { name: 'ダークにする' }));

    expect(document.documentElement).toHaveClass('dark');
    expect(window.localStorage.getItem('waha-editor-theme')).toBe('dark');
    expect(screen.getByRole('button', { name: 'ライトにする' })).toBeInTheDocument();
  });

  it('ノードの × で、ノードとつながる線を消せる。開始ノードは消せない理由を出す', async () => {
    render(<App />);
    await openFirst();

    expect(
      screen.getAllByLabelText('開始ノードは 1 つ必要なため、消せません').length,
    ).toBeGreaterThan(0);
    // React Flow は、大きさを測るまでノードを visibility: hidden にする（jsdom では測れない）
    await userEvent.click(screen.getByLabelText('ノード「生成AI」を削除'));

    expect(document.querySelector('[data-node-id="answer"]')).toBeNull();
    expect(saveState()).toHaveTextContent('未保存の変更あり');
    await userEvent.click(screen.getByRole('button', { name: '保存' }));
    await screen.findByText('保存しました');
    const saved = mocked.updateWorkflow.mock.calls[0][1];
    expect(saved.nodes.map((n) => n.id)).toEqual(['start', 'end']);
    expect(saved.edges).toEqual([]);
  });

  it('パレットのクリックでノードを足し、右のパネルで設定できる', async () => {
    render(<App />);
    await openFirst();

    await userEvent.click(screen.getByRole('button', { name: '条件分岐を足す' }));

    const panel = await screen.findByRole('complementary', { name: 'プロパティ' });
    expect(panel).toHaveTextContent('条件分岐ノード');
    expect(within(panel).getByLabelText('ノードの名前')).toHaveValue('条件分岐');
  });

  it('試し実行は、未保存なら保存してから動かし、ノードに成功の印を付ける', async () => {
    mocked.runWorkflow.mockResolvedValue({
      output: '{"answer":"答え"}',
      error: null,
      steps: [
        { nodeId: 'start', name: '開始', type: 'start', inputs: [], outputs: [] },
        { nodeId: 'answer', name: '生成AI', type: 'llm', inputs: [], outputs: [] },
      ],
    });
    render(<App />);
    await openFirst();
    await userEvent.type(screen.getByLabelText('ワークフロー名'), 'x');

    await userEvent.click(screen.getByRole('button', { name: '試し実行' }));
    await userEvent.type(screen.getByLabelText('試し実行の質問'), 'こんにちは');
    await userEvent.click(screen.getByRole('button', { name: '保存して試し実行' }));

    expect(await screen.findByLabelText('回答')).toHaveTextContent('答え');
    expect(mocked.updateWorkflow).toHaveBeenCalledOnce();
    expect(mocked.runWorkflow).toHaveBeenCalledWith('wf-1', {
      question: 'こんにちは',
      attachment: null,
      history: [],
    });
    expect(document.querySelector('[data-node-id="answer"]')).toHaveAttribute(
      'data-status',
      'success',
    );
  });

  it('はじめの画面と、上部バーのサービス ID から、サービス ID を調べるダイアログを開く', async () => {
    render(<App />);
    await userEvent.click(await screen.findByRole('button', { name: /どのサービス ID が/ }));
    expect(screen.getByRole('dialog', { name: 'サービス ID を調べる' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: '閉じる' }));

    await openFirst();
    await userEvent.click(screen.getByRole('button', { name: 'assistant-1' }));

    const dialog = screen.getByRole('dialog', { name: 'サービス ID を調べる' });
    expect(await within(dialog).findByText(/社内QA/)).toBeInTheDocument();
    expect(mocked.resolveServiceId).toHaveBeenCalledWith('assistant-1');
  });

  it('ワークフローを開くと、はじめの手順を出す', async () => {
    render(<App />);
    await openFirst();

    expect(screen.getByRole('region', { name: 'はじめの手順' })).toBeInTheDocument();
    expect(screen.getByRole('listitem', { name: '保存する（済み）' })).toBeInTheDocument();
  });
});
