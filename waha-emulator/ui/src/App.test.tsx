import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { App } from './App';
import * as api from './api/client';
import type { Resolution } from './api/types';
import type { GraphData } from './api/types';
import { newGraph } from './editor/model';
import { cleanPortConfig } from './editor/portGraph';
import { CATALOG } from './test/catalog';

vi.mock('./api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./api/client')>();
  return {
    ...actual,
    listWorkflows: vi.fn(),
    getWorkflow: vi.fn(),
    migrateWorkflow: vi.fn(),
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
function migrated(graph: GraphData): GraphData {
  return {
    ...graph,
    version: 5,
    nodes: graph.nodes.map((node) => ({ ...node, config: cleanPortConfig(node.type, node.config ?? {}) })),
    edges: graph.edges.map((edge) => ({ ...edge, kind: 'control' })),
  };
}
const SAVED = { ...migrated(newGraph('wf-1', '社内QA', ['assistant-1'])), revision: 1 };
const OTHER = { ...migrated(newGraph('wf-2', '別', ['other'])), revision: 1 };

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
}

beforeEach(() => {
  mocked.listWorkflows.mockResolvedValue([
    { id: 'wf-1', name: '社内QA', serviceIds: ['assistant-1'] },
    { id: 'wf-2', name: '別', serviceIds: ['other'] },
  ]);
  mocked.getWorkflow.mockResolvedValue(structuredClone(SAVED));
  mocked.migrateWorkflow.mockImplementation((graph) => Promise.resolve(migrated(graph)));
  mocked.getPropertyCatalog.mockResolvedValue(CATALOG);
  mocked.validateWorkflow.mockResolvedValue({ ok: true });
  mocked.updateWorkflow.mockImplementation((_id, graph) =>
    Promise.resolve({ ...graph, revision: (graph.revision ?? 0) + 1 }),
  );
  mocked.createWorkflow.mockImplementation((graph) => Promise.resolve({ ...graph, revision: 1 }));
  mocked.listServiceIds.mockResolvedValue({ services: [], templates: [], catchAll: [] });
  mocked.listExecutions.mockResolvedValue([]);
  mocked.resolveServiceId.mockImplementation((serviceId) =>
    Promise.resolve({ ...resolution(serviceId), source: 'exact', workflowName: '社内QA' }),
  );
});

/** サービス ID の解決結果（登録なし）。 */
function resolution(serviceId: string): Resolution {
  return {
    serviceId,
    source: 'unregistered',
    pattern: null,
    origin: null,
    workflowId: null,
    workflowName: null,
    kind: null,
    models: [],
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
  it('旧版を開くと入力参照へ変換し、保存まで未保存として扱う', async () => {
    const legacy = newGraph('wf-1', '社内QA', ['assistant-1']);
    mocked.getWorkflow.mockResolvedValueOnce(legacy);
    render(<App />);
    await openFirst();
    expect(mocked.migrateWorkflow).toHaveBeenCalledWith(legacy);
    expect(saveState()).toHaveTextContent('未保存');
    await userEvent.click(screen.getByRole('button', { name: '保存' }));
    await screen.findByText('保存しました');
    expect(mocked.updateWorkflow.mock.calls[0][1].version).toBe(5);
    expect(saveState()).toHaveTextContent('保存済み');
  });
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

  it('A→Bの順で開いたら、Aの応答が遅くてもBを表示し続ける', async () => {
    const first = deferred<GraphData>();
    const second = deferred<GraphData>();
    mocked.getWorkflow.mockImplementation((id) => (id === 'wf-1' ? first.promise : second.promise));
    render(<App />);

    fireEvent.click(await screen.findByRole('button', { name: /^社内QA\s*assistant-1/ }));
    fireEvent.click(screen.getByRole('button', { name: /^別\s*other/ }));
    await waitFor(() => expect(mocked.getWorkflow).toHaveBeenCalledTimes(2));
    await act(async () => second.resolve(structuredClone(OTHER)));
    expect(await screen.findByLabelText('ワークフロー名')).toHaveValue('別');

    await act(async () => first.resolve(structuredClone(SAVED)));
    expect(screen.getByLabelText('ワークフロー名')).toHaveValue('別');
  });

  it('古いワークフローの移行応答が、新しく開いたワークフローを上書きしない', async () => {
    const migration = deferred<GraphData>();
    const legacy = newGraph('wf-1', '旧版', ['assistant-1']);
    mocked.getWorkflow.mockImplementation((id) =>
      Promise.resolve(id === 'wf-1' ? structuredClone(legacy) : structuredClone(OTHER)),
    );
    mocked.migrateWorkflow.mockReturnValueOnce(migration.promise);
    render(<App />);

    fireEvent.click(await screen.findByRole('button', { name: /^社内QA\s*assistant-1/ }));
    await waitFor(() => expect(mocked.migrateWorkflow).toHaveBeenCalledWith(legacy));
    fireEvent.click(screen.getByRole('button', { name: /^別\s*other/ }));
    expect(await screen.findByLabelText('ワークフロー名')).toHaveValue('別');

    await act(async () => migration.resolve(migrated(legacy)));
    expect(screen.getByLabelText('ワークフロー名')).toHaveValue('別');
  });

  it('開く処理中に新規作成したら、古い取得応答で新規定義を上書きしない', async () => {
    const loading = deferred<GraphData>();
    mocked.getWorkflow.mockReturnValue(loading.promise);
    render(<App />);

    fireEvent.click(await screen.findByRole('button', { name: /^社内QA\s*assistant-1/ }));
    await userEvent.click(screen.getByRole('button', { name: '新しいワークフロー' }));
    const dialog = screen.getByRole('dialog', { name: '新しいワークフロー' });
    await userEvent.type(within(dialog).getByLabelText('ID'), 'new-one');
    await userEvent.type(within(dialog).getByLabelText('名前'), '新規');
    await userEvent.type(within(dialog).getByLabelText('サービス ID'), 'new-service');
    await userEvent.click(within(dialog).getByRole('button', { name: '作成' }));
    expect(await screen.findByLabelText('ワークフロー名')).toHaveValue('新規');

    await act(async () => loading.resolve(structuredClone(SAVED)));
    expect(screen.getByLabelText('ワークフロー名')).toHaveValue('新規');
    expect(saveState()).toHaveTextContent('未保存（新規）');
  });

  it('取得処理中のワークフローを削除したら、古い取得応答で開き直さない', async () => {
    const loading = deferred<GraphData>();
    mocked.getWorkflow.mockReturnValue(loading.promise);
    mocked.deleteWorkflow.mockResolvedValue(undefined);
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    render(<App />);

    fireEvent.click(await screen.findByRole('button', { name: /^社内QA\s*assistant-1/ }));
    fireEvent.click(screen.getByRole('button', { name: '社内QAを削除' }));
    await waitFor(() => expect(mocked.deleteWorkflow).toHaveBeenCalledWith('wf-1'));
    await act(async () => loading.resolve(structuredClone(SAVED)));

    expect(screen.queryByLabelText('ワークフロー名')).not.toBeInTheDocument();
  });

  it('削除処理中に別のワークフローを開いたら、遅い削除完了で新しい画面を閉じない', async () => {
    const deleting = deferred<void>();
    mocked.deleteWorkflow.mockReturnValue(deleting.promise);
    mocked.getWorkflow.mockImplementation((id) =>
      Promise.resolve(id === 'wf-1' ? structuredClone(SAVED) : structuredClone(OTHER)),
    );
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    render(<App />);
    await openFirst();

    await userEvent.click(screen.getByRole('button', { name: /^ワークフロー$/ }));
    fireEvent.click(screen.getByRole('button', { name: '社内QAを削除' }));
    fireEvent.click(screen.getByRole('button', { name: /^別\s*other/ }));
    expect(await screen.findByLabelText('ワークフロー名')).toHaveValue('別');

    await act(async () => deleting.resolve());
    expect(screen.getByLabelText('ワークフロー名')).toHaveValue('別');
  });

  it('破棄された取得処理のエラーは、現在のワークフローへ通知しない', async () => {
    const first = deferred<GraphData>();
    mocked.getWorkflow.mockImplementation((id) =>
      id === 'wf-1' ? first.promise : Promise.resolve(structuredClone(OTHER)),
    );
    render(<App />);

    fireEvent.click(await screen.findByRole('button', { name: /^社内QA\s*assistant-1/ }));
    fireEvent.click(screen.getByRole('button', { name: /^別\s*other/ }));
    expect(await screen.findByLabelText('ワークフロー名')).toHaveValue('別');
    await act(async () => first.reject(new api.ApiError(500, '古い取得の失敗')));

    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.getByLabelText('ワークフロー名')).toHaveValue('別');
  });

  it('最新のワークフロー取得が失敗したら、従来どおり通知する', async () => {
    mocked.getWorkflow.mockRejectedValue(new api.ApiError(500, '取得に失敗しました'));
    render(<App />);

    await userEvent.click(await screen.findByRole('button', { name: /^社内QA\s*assistant-1/ }));

    expect(await screen.findByRole('alert')).toHaveTextContent('取得に失敗しました');
  });

  it('入力元を選ぶと線を描かずに版5のノードへ保存する', async () => {
    render(<App />);
    await openFirst();
    fireEvent.click(screen.getByTestId('node-llm'));
    const panel = screen.getByRole('complementary', { name: 'プロパティ' });
    await userEvent.selectOptions(within(panel).getByRole('combobox', { name: '文章' }),
      within(panel).getAllByRole('option', { name: '開始 → 質問' })[0]);
    await userEvent.click(screen.getByRole('button', { name: '保存' }));
    await screen.findByText('保存しました');
    const definition = mocked.updateWorkflow.mock.calls[0][1];
    expect(definition.edges).toHaveLength(2);
    expect(definition.edges.every((edge) => edge.kind === 'control')).toBe(true);
    expect(definition.nodes.find((node) => node.type === 'llm')?.inputs).toEqual({
      text: { nodeId: 'start', portId: 'question' },
    });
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

  it('平文の秘密で保存に失敗すると対象ノードを開く', async () => {
    mocked.validateWorkflow.mockRejectedValue(
      new api.ApiError(400, 'ノード「answer」の API_KEY は平文です。環境変数を使ってください'),
    );
    render(<App />);
    await openFirst();
    await userEvent.type(screen.getByLabelText('ワークフロー名'), 'x');
    await userEvent.click(screen.getByRole('button', { name: '保存' }));

    expect(await screen.findByRole('complementary', { name: 'プロパティ' })).toHaveTextContent(
      '生成AIノード',
    );
    expect(mocked.updateWorkflow).not.toHaveBeenCalled();
  });

  it('サービス ID の重複（409）の理由を出す', async () => {
    mocked.updateWorkflow.mockRejectedValue(new api.ApiError(409, 'サービス ID は使われています'));
    render(<App />);
    await openFirst();
    await userEvent.type(screen.getByLabelText('ワークフロー名'), 'x');

    await userEvent.click(screen.getByRole('button', { name: '保存' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('サービス ID は使われています');
  });

  it('更新競合では編集を保持し、JSON退避か最新再読込を選べる', async () => {
    mocked.updateWorkflow.mockRejectedValue(
      new api.ApiError(
        409,
        '別の画面でワークフローが更新されました。編集内容を退避するか、最新を読み込んでください',
        'revision_conflict',
      ),
    );
    const createObjectURL = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:backup');
    const revokeObjectURL = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined);
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    render(<App />);
    await openFirst();
    await userEvent.type(screen.getByLabelText('ワークフロー名'), '（編集中）');
    await userEvent.click(screen.getByRole('button', { name: '保存' }));

    let alert = await screen.findByRole('alert');
    expect(screen.getByLabelText('ワークフロー名')).toHaveValue('社内QA（編集中）');
    await userEvent.click(within(alert).getByRole('button', { name: '編集内容をJSONに退避' }));
    expect(createObjectURL).toHaveBeenCalledOnce();
    expect(click).toHaveBeenCalledOnce();
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:backup');

    mocked.getWorkflow.mockResolvedValueOnce({ ...SAVED, name: '他者の更新', revision: 2 });
    await userEvent.click(screen.getByRole('button', { name: '保存' }));
    alert = await screen.findByRole('alert');
    await userEvent.click(within(alert).getByRole('button', { name: '最新を読み込む' }));

    await waitFor(() =>
      expect(screen.getByLabelText('ワークフロー名')).toHaveValue('他者の更新'),
    );
    expect(saveState()).toHaveTextContent('保存済み');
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
    const legacyTemplate = mocked.migrateWorkflow.mock.calls[0][0];
    expect(legacyTemplate.nodes.find((node) => node.id === 'end-ok')?.config).not.toHaveProperty('fixedText');
    const created = mocked.createWorkflow.mock.calls[0][0];
    expect(created).toEqual(
      expect.objectContaining({ id: 'wf-rag', name: 'RAG', serviceIds: ['svc-rag'], version: 5 }),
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

  it('新しい Echo ノードにはカタログの固定値を使う', async () => {
    const catalog = structuredClone(CATALOG);
    const echo = catalog.vendors!.generativeAi.find((vendor) => vendor.name === 'Echo')!;
    echo.fixed.MODEL_NAME = 'catalog-model';
    mocked.getPropertyCatalog.mockResolvedValue(catalog);
    render(<App />);
    await userEvent.click(await screen.findByRole('button', { name: '新しいワークフロー' }));
    const dialog = screen.getByRole('dialog', { name: '新しいワークフロー' });
    await userEvent.type(within(dialog).getByLabelText('ID'), 'catalog-check');
    await userEvent.type(within(dialog).getByLabelText('名前'), '確認');
    await userEvent.type(within(dialog).getByLabelText('サービス ID'), 'catalog-check');
    await userEvent.click(within(dialog).getByRole('button', { name: '作成' }));
    await userEvent.click(screen.getByRole('button', { name: '保存' }));
    await screen.findByText('保存しました');
    const graph = mocked.createWorkflow.mock.calls[0][0];
    expect(graph.nodes.find((node) => node.type === 'llm')?.config?.properties?.MODEL_NAME).toBe(
      'catalog-model',
    );
  });

  it('旧カタログでも Echo のワークフローを作成できる', async () => {
    mocked.getPropertyCatalog.mockResolvedValue({ ...CATALOG, vendors: undefined });
    render(<App />);
    await userEvent.click(await screen.findByRole('button', { name: '新しいワークフロー' }));
    const dialog = screen.getByRole('dialog', { name: '新しいワークフロー' });
    await userEvent.type(within(dialog).getByLabelText('ID'), 'legacy-check');
    await userEvent.type(within(dialog).getByLabelText('名前'), '旧形式');
    await userEvent.type(within(dialog).getByLabelText('サービス ID'), 'legacy-check');
    await userEvent.click(within(dialog).getByRole('button', { name: '作成' }));
    await userEvent.click(screen.getByRole('button', { name: '保存' }));
    await screen.findByText('保存しました');
    const graph = mocked.createWorkflow.mock.calls[0][0];
    expect(graph.nodes.find((node) => node.type === 'llm')?.config?.properties).toMatchObject({
      VENDOR: 'Echo',
      URL: 'http://echo.invalid',
      API_KEY: 'echo',
      MODEL_NAME: 'echo',
    });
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

  it('パレットで追加した生成AI もカタログの Echo の接続値を使う', async () => {
    const catalog = structuredClone(CATALOG);
    catalog.vendors!.generativeAi.find((vendor) => vendor.name === 'Echo')!.fixed.MODEL_NAME =
      'catalog-node';
    mocked.getPropertyCatalog.mockResolvedValue(catalog);
    render(<App />);
    await openFirst();
    await userEvent.click(screen.getByRole('button', { name: '生成AIを足す' }));
    await userEvent.click(screen.getByRole('button', { name: '保存' }));
    await screen.findByText('保存しました');
    const graph = mocked.updateWorkflow.mock.calls[0][1];
    expect(graph.nodes.find((node) => node.id === 'llm')?.config?.properties?.MODEL_NAME).toBe(
      'catalog-node',
    );
  });

  it('埋め込みノードには埋め込み用カタログの Echo の接続値を使う', async () => {
    const catalog = structuredClone(CATALOG);
    catalog.vendors!.embedding[0].fixed.MODEL_NAME = 'embedding-catalog';
    mocked.getPropertyCatalog.mockResolvedValue(catalog);
    render(<App />);
    await openFirst();
    await userEvent.click(screen.getByRole('button', { name: '埋め込みを足す' }));
    await userEvent.click(screen.getByRole('button', { name: '保存' }));
    await screen.findByText('保存しました');
    const graph = mocked.updateWorkflow.mock.calls[0][1];
    expect(graph.nodes.find((node) => node.type === 'embedding')?.config?.properties).toMatchObject({
      MODEL_NAME: 'embedding-catalog',
      TENANT_ID: 'tenant-default',
      VDB_TABLE_NAME: 'docs',
    });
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
