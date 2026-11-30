import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import * as api from '../api/client';
import type { Execution, Resolution, ServiceIdList } from '../api/types';
import { ServiceIdDialog } from './ServiceIdDialog';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>();
  return {
    ...actual,
    resolveServiceId: vi.fn(),
    listServiceIds: vi.fn(),
    listExecutions: vi.fn(),
  };
});

const mocked = vi.mocked(api);

function resolution(overrides: Partial<Resolution>): Resolution {
  return {
    serviceId: 'svc',
    source: 'exact',
    pattern: 'svc',
    origin: 'エディター（オンプレの DB の waha スキーマ）',
    workflowId: null,
    workflowName: null,
    kind: 'chat',
    models: [],
    error: null,
    notes: [],
    ...overrides,
  };
}

const EDITOR = resolution({
  serviceId: 'my-chat',
  pattern: 'my-chat',
  workflowId: 'qa',
  workflowName: '社内QA',
  models: [
    {
      node: '回答',
      role: '生成AI',
      vendor: 'Bedrock',
      model: 'anthropic.claude-haiku-4-5',
    },
  ],
});
const CATCH_ALL = resolution({
  serviceId: 'typo',
  source: 'catch-all',
  pattern: '*',
  workflowId: 'default',
  workflowName: '既定',
  models: [{ node: '回答', role: '生成AI', vendor: 'Echo', model: 'echo' }],
  notes: ['このサービス ID は登録がないため、受け皿（サービス ID「*」）のワークフローで動きます'],
});
const LIST: ServiceIdList = {
  services: [EDITOR],
  templates: [
    resolution({
      serviceId: 'kb-learn-*',
      source: 'prefix',
      pattern: 'kb-learn-*',
      workflowId: 'kb-learn-template',
      kind: 'learn',
    }),
  ],
  catchAll: [resolution({ serviceId: '*', source: 'catch-all', pattern: '*' })],
};
const EXECUTIONS: Execution[] = [
  {
    at: '2026-11-29T01:02:03+00:00',
    serviceId: 'typo',
    kind: 'chat',
    source: 'catch-all',
    pattern: '*',
    workflowId: 'default',
    workflowName: '既定',
    error: null,
  },
  {
    at: '2026-11-29T01:01:00+00:00',
    serviceId: 'kb-sync-typo',
    kind: 'sync',
    source: 'unregistered',
    pattern: null,
    workflowId: null,
    workflowName: null,
    error: 'サービス ID「kb-sync-typo」のワークフローが登録されていません',
  },
  {
    at: '2026-11-29T01:00:00+00:00',
    serviceId: 'my-chat',
    kind: 'chat',
    source: 'exact',
    pattern: 'my-chat',
    workflowId: 'qa',
    workflowName: '社内QA',
    error: null,
  },
];

beforeEach(() => {
  mocked.listServiceIds.mockResolvedValue(LIST);
  mocked.listExecutions.mockResolvedValue(EXECUTIONS);
  mocked.resolveServiceId.mockImplementation((id) =>
    Promise.resolve(id === 'my-chat' ? EDITOR : { ...CATCH_ALL, serviceId: id }),
  );
});

afterEach(() => vi.clearAllMocks());

describe('ServiceIdDialog', () => {
  it('サービス ID を入れて調べると、当たり方・場所・ワークフロー・種類・モデルを出す', async () => {
    render(<ServiceIdDialog onClose={vi.fn()} />);

    await userEvent.type(screen.getByLabelText('調べるサービス ID'), 'my-chat');
    await userEvent.click(screen.getByRole('button', { name: '調べる' }));

    const card = await screen.findByRole('region', { name: '調べた結果' });
    expect(mocked.resolveServiceId).toHaveBeenCalledWith('my-chat');
    expect(within(card).getByText('完全一致')).toBeInTheDocument();
    expect(within(card).getByText('チャット')).toBeInTheDocument();
    expect(
      within(card).getByText('エディター（オンプレの DB の waha スキーマ）'),
    ).toBeInTheDocument();
    expect(within(card).getByText(/社内QA/)).toBeInTheDocument();
    expect(within(card).getByText('Bedrock')).toBeInTheDocument();
    expect(within(card).getByText('anthropic.claude-haiku-4-5')).toBeInTheDocument();
  });

  it('開いたときのサービス ID を調べ、受け皿で動くなら注意を出す', async () => {
    render(<ServiceIdDialog initialServiceId="typo" onClose={vi.fn()} />);

    const card = await screen.findByRole('region', { name: '調べた結果' });
    expect(within(card).getByText('受け皿 *')).toBeInTheDocument();
    expect(within(card).getByText(/受け皿（サービス ID「\*」）のワークフローで動きます/)).toBeInTheDocument();
  });

  it('登録のないサービス ID は、呼ぶと失敗すると出す', async () => {
    mocked.resolveServiceId.mockResolvedValue(
      resolution({
        serviceId: 'nothing',
        source: 'unregistered',
        pattern: null,
        origin: null,
        kind: null,
        error: 'サービス ID「nothing」のワークフローが登録されていません',
      }),
    );
    render(<ServiceIdDialog initialServiceId="nothing" onClose={vi.fn()} />);

    const card = await screen.findByRole('region', { name: '調べた結果' });
    expect(within(card).getByText('登録なし（失敗）')).toBeInTheDocument();
    expect(within(card).getByText('— 呼ぶと失敗します')).toBeInTheDocument();
    expect(within(card).getByRole('alert')).toHaveTextContent('登録されていません');
  });

  it('先に頼んだ調べものの応答が後から届いても、最後に調べたものを出す', async () => {
    let finishFirst: (value: Resolution) => void = () => {};
    mocked.resolveServiceId
      .mockImplementationOnce(() => new Promise((resolve) => (finishFirst = resolve)))
      .mockImplementationOnce(() => Promise.resolve(EDITOR));
    render(<ServiceIdDialog initialServiceId="typo" onClose={vi.fn()} />);
    const list = await screen.findByRole('region', { name: '登録済みのサービス ID' });

    await userEvent.click(within(list).getByRole('button', { name: /my-chat/ }));
    finishFirst({ ...CATCH_ALL, serviceId: 'typo' });

    const card = await screen.findByRole('region', { name: '調べた結果' });
    await waitFor(() => expect(within(card).getAllByText('my-chat').length).toBeGreaterThan(0));
    expect(within(card).queryByText('typo')).not.toBeInTheDocument();
  });

  it('空のまま調べると、前の結果を消し、理由を出して API を呼ばない', async () => {
    render(<ServiceIdDialog initialServiceId="my-chat" onClose={vi.fn()} />);
    await screen.findByRole('region', { name: '調べた結果' });
    mocked.resolveServiceId.mockClear();

    await userEvent.clear(screen.getByLabelText('調べるサービス ID'));
    await userEvent.click(screen.getByRole('button', { name: '調べる' }));

    expect(screen.queryByRole('region', { name: '調べた結果' })).not.toBeInTheDocument();

    expect(screen.getByRole('alert')).toHaveTextContent('サービス ID を入れてください');
    expect(mocked.resolveServiceId).not.toHaveBeenCalled();
  });

  it('登録済みの一覧（完全一致・末尾 *・受け皿）を出し、押すと調べる', async () => {
    render(<ServiceIdDialog onClose={vi.fn()} />);
    const list = await screen.findByRole('region', {
      name: '登録済みのサービス ID',
    });

    expect(within(list).getByText('kb-learn-*')).toBeInTheDocument();
    expect(within(list).getByText('末尾 *')).toBeInTheDocument();
    expect(within(list).getByText('*')).toBeInTheDocument();
    expect(within(list).getByText('学習')).toBeInTheDocument();
    await userEvent.click(within(list).getByRole('button', { name: /my-chat/ }));

    expect(mocked.resolveServiceId).toHaveBeenCalledWith('my-chat');
  });

  it('最近の呼び出しで、失敗・受け皿で動いたものを警告として出す', async () => {
    render(<ServiceIdDialog onClose={vi.fn()} />);
    const recent = await screen.findByRole('region', {
      name: '最近の呼び出し',
    });

    expect(
      await within(recent).findByText(/1 回失敗しました（登録なし・種類違い）。1 回は受け皿 \* で動きました/),
    ).toBeInTheDocument();
    expect(within(recent).getByText(/受け皿で動いた/)).toBeInTheDocument();
    expect(within(recent).getByText(/失敗: サービス ID「kb-sync-typo」/)).toBeInTheDocument();
    expect(within(recent).getByText(/同期/)).toBeInTheDocument();
    expect(within(recent).getByText(/社内QA/)).toBeInTheDocument();
  });

  it('SecuAiGent の入れ場所（画面・項目・DB の列）と、ワークフローを選ぶ順を出す', () => {
    render(<ServiceIdDialog onClose={vi.fn()} />);
    const binding = screen.getByRole('region', {
      name: 'サービス ID の結びつき',
    });

    expect(
      within(binding).getByText(/接続サーバー「セキュア」を選ぶと出る「サービスID」/),
    ).toBeInTheDocument();
    expect(within(binding).getByText('DB: assistants_endpoints.model')).toBeInTheDocument();
    expect(within(binding).getByText(/学習データ学習用サービスID/)).toBeInTheDocument();
    expect(within(binding).getByText('DB: indexes.add')).toBeInTheDocument();
    expect(within(binding).getByText('DB: indexes.get')).toBeInTheDocument();
    expect(within(binding).getByText('DB: indexes.delete')).toBeInTheDocument();
    expect(within(binding).getByText(/前の部分が長いほう/)).toBeInTheDocument();
    expect(within(binding).getByText(/どれにも当たらなければ失敗/)).toBeInTheDocument();
    expect(within(binding).queryByText(/WAHA_WORKFLOWS_FILE/)).not.toBeInTheDocument();
  });

  it('呼んでも動かない理由があれば、失敗すると出す', async () => {
    mocked.resolveServiceId.mockResolvedValue(
      resolution({
        serviceId: 'kb-learn-HR',
        source: 'prefix',
        pattern: 'kb-learn-*',
        kind: 'learn',
        error: 'サービス ID の接尾辞が不正です',
      }),
    );
    render(<ServiceIdDialog initialServiceId="kb-learn-HR" onClose={vi.fn()} />);

    const card = await screen.findByRole('region', { name: '調べた結果' });
    expect(within(card).getByText('に当たりますが、呼ぶと失敗します')).toBeInTheDocument();
    expect(within(card).getByText('kb-learn-*')).toBeInTheDocument();
    expect(within(card).getByRole('alert')).toHaveTextContent('サービス ID の接尾辞が不正です');
  });

  it('一覧が読めないときは、理由を出す', async () => {
    mocked.listServiceIds.mockRejectedValue(new api.ApiError(0, 'エミュレーターに接続できません'));
    render(<ServiceIdDialog onClose={vi.fn()} />);

    expect(
      await screen.findByText(/一覧を読めません: エミュレーターに接続できません/),
    ).toBeInTheDocument();
  });

  it('Escape と閉じるボタンで閉じる', async () => {
    const onClose = vi.fn();
    render(<ServiceIdDialog onClose={onClose} />);

    await userEvent.keyboard('{Escape}');
    await userEvent.click(screen.getByRole('button', { name: '閉じる' }));

    expect(onClose).toHaveBeenCalledTimes(2);
  });
});
