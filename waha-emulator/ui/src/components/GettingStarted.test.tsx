import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import * as api from '../api/client';
import type { Execution } from '../api/types';
import { newGraph, toFlow, type FlowNode } from '../editor/model';
import {
  GETTING_STARTED_HIDDEN_KEY,
  calledFromSecuAiGent,
  hasRealLlm,
} from '../editor/gettingStarted';
import { GettingStarted } from './GettingStarted';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>();
  return { ...actual, listExecutions: vi.fn() };
});

const mocked = vi.mocked(api);

function nodesWithVendor(vendor: string): FlowNode[] {
  const { nodes } = toFlow(newGraph('wf-1', 'x', ['svc']));
  return nodes.map((node) =>
    node.data.nodeType === 'llm'
      ? {
          ...node,
          data: {
            ...node.data,
            config: { ...node.data.config, properties: { VENDOR: vendor } },
          },
        }
      : node,
  );
}

function setup(props: Partial<Parameters<typeof GettingStarted>[0]> = {}) {
  const onShowServiceId = vi.fn();
  render(
    <GettingStarted
      workflowId="wf-1"
      nodes={nodesWithVendor('Echo')}
      serviceIds={['svc']}
      dirty
      isNew
      ranOk={false}
      onShowServiceId={onShowServiceId}
      {...props}
    />,
  );
  return onShowServiceId;
}

beforeEach(() => {
  mocked.listExecutions.mockResolvedValue([]);
});

afterEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear();
});

describe('hasRealLlm', () => {
  it('生成AI がどれも Echo 以外なら true（ID の 99 も Echo）', () => {
    expect(hasRealLlm(nodesWithVendor('Bedrock'))).toBe(true);
    expect(hasRealLlm(nodesWithVendor('Echo'))).toBe(false);
    expect(hasRealLlm(nodesWithVendor('99'))).toBe(false);
    expect(hasRealLlm(nodesWithVendor('${LLM_VENDOR}'))).toBe(false);
  });
});

describe('hasRealLlm（埋め込み）', () => {
  it('学習・削除・同期のワークフローでは、埋め込みノードの VENDOR で判定する', () => {
    const { nodes } = toFlow(newGraph('kb', 'x', ['kb-learn'], 'learn'));
    expect(hasRealLlm(nodes)).toBe(false);

    const embed = nodes.find((n) => n.id === 'embed') as FlowNode;
    embed.data.config = { ...embed.data.config, properties: { VENDOR: 'Bedrock' } };
    expect(hasRealLlm(nodes)).toBe(true);
  });
});

describe('calledFromSecuAiGent', () => {
  it('このワークフローがサービス ID（完全一致か末尾 *）で呼ばれ、動いていれば true', () => {
    const run: Execution = {
      at: '',
      serviceId: 'svc',
      kind: 'chat',
      source: 'exact',
      pattern: 'svc',
      workflowId: 'wf-1',
      workflowName: 'x',
      error: null,
    };
    expect(calledFromSecuAiGent([run], 'wf-1', ['svc'])).toBe(true);
    expect(
      calledFromSecuAiGent(
        [{ ...run, serviceId: 'kb-learn-hr', source: 'prefix', pattern: 'kb-learn-*' }],
        'wf-1',
        ['kb-learn-*'],
      ),
    ).toBe(true);
    // 受け皿で動いた・失敗した呼び出しは、サービス ID を入れたことにならない
    expect(calledFromSecuAiGent([{ ...run, source: 'catch-all' }], 'wf-1', ['*'])).toBe(false);
    expect(calledFromSecuAiGent([{ ...run, error: '種類が違います' }], 'wf-1', ['svc'])).toBe(
      false,
    );
    expect(calledFromSecuAiGent([run], 'wf-2', ['svc'])).toBe(false);
  });
});

describe('GettingStarted', () => {
  it('はじめは何も済んでおらず、手順と次にやることを出す', () => {
    setup();

    expect(screen.getByText('0/4')).toBeInTheDocument();
    expect(screen.getByText(/右の「接続先」で VENDOR を選ぶ/)).toBeInTheDocument();
    expect(screen.getByText(/アシスタントの「サービスID」に svc を入れて/)).toBeInTheDocument();
    // 保存していなければ、呼ばれたかは確かめない
    expect(mocked.listExecutions).not.toHaveBeenCalled();
  });

  it('接続先・保存・試し実行・SecuAiGent からの呼び出しが済むと、印を付ける', async () => {
    mocked.listExecutions.mockResolvedValue([
      {
        at: '',
        serviceId: 'svc',
        kind: 'chat',
        source: 'exact',
        pattern: 'svc',
        workflowId: 'wf-1',
        workflowName: 'x',
        error: null,
      },
    ]);
    setup({
      nodes: nodesWithVendor('Bedrock'),
      dirty: false,
      isNew: false,
      ranOk: true,
    });

    expect(await screen.findByText('4/4')).toBeInTheDocument();
    expect(
      screen.getByRole('listitem', { name: 'SecuAiGent から呼ぶ（済み）' }),
    ).toBeInTheDocument();
  });

  it('「入れる場所」を押すと、サービス ID を調べる', async () => {
    const onShowServiceId = setup();

    await userEvent.click(screen.getByRole('button', { name: /サービス ID を入れる場所/ }));

    expect(onShowServiceId).toHaveBeenCalledWith('svc');
  });

  it('閉じると消え、次からも出さない', async () => {
    setup();

    await userEvent.click(screen.getByRole('button', { name: 'はじめの手順を閉じる' }));

    expect(screen.queryByRole('region', { name: 'はじめの手順' })).not.toBeInTheDocument();
    expect(window.localStorage.getItem(GETTING_STARTED_HIDDEN_KEY)).toBe('1');
  });

  it('畳むと、手順を隠す', async () => {
    setup();

    await userEvent.click(screen.getByRole('button', { name: /はじめの手順/, expanded: true }));

    expect(screen.queryByText('保存する')).not.toBeInTheDocument();
  });

  it('compact のときは、畳んで出す', () => {
    setup({ compact: true });

    expect(screen.getByText('0/4')).toBeInTheDocument();
    expect(screen.queryByText('保存する')).not.toBeInTheDocument();
  });

  it('呼び出しの記録を読めないときは、理由を出す', async () => {
    mocked.listExecutions.mockRejectedValue(new Error('接続できません'));
    setup({ dirty: false, isNew: false });

    expect(
      await screen.findByText(/呼び出しの記録を読めません: 接続できません/),
    ).toBeInTheDocument();
  });
});
