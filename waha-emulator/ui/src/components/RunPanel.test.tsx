import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import * as api from '../api/client';
import { answerOf } from '../editor/answer';
import { RunPanel } from './RunPanel';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>();
  return { ...actual, runWorkflow: vi.fn() };
});

afterEach(() => vi.clearAllMocks());

describe('answerOf', () => {
  it('回答の JSON なら本文を取り出す', () => {
    expect(answerOf('{"answer":"こんにちは","references":[]}')).toBe('こんにちは');
  });

  it('JSON でなければ、そのまま返す', () => {
    expect(answerOf('本文だけ')).toBe('本文だけ');
  });
});

describe('RunPanel', () => {
  it('質問が空のあいだは押せない', () => {
    render(<RunPanel graphId="wf" dirty={false} />);

    expect(screen.getByRole('button', { name: '試し実行' })).toBeDisabled();
  });

  it('未保存の変更があるときは押せず、理由を出す', async () => {
    render(<RunPanel graphId="wf" dirty />);
    await userEvent.type(screen.getByLabelText('試し実行の質問'), 'x');

    expect(screen.getByRole('button', { name: '試し実行' })).toBeDisabled();
    expect(screen.getByText(/保存してから/)).toBeInTheDocument();
  });

  it('質問を送り、回答を出す', async () => {
    vi.mocked(api.runWorkflow).mockResolvedValue({
      output: '{"answer":"回答です"}',
      error: null,
      steps: [
        {
          nodeId: 'start',
          name: '開始',
          type: 'start',
          inputs: [],
          outputs: [{ label: '質問', value: '旅費は？' }],
        },
        {
          nodeId: 'answer',
          name: '回答',
          type: 'llm',
          inputs: [{ label: '送った文章', value: '一言で\n\n旅費は？' }],
          outputs: [{ label: '答え', value: '回答です' }],
        },
      ],
    });
    render(<RunPanel graphId="wf" dirty={false} />);

    await userEvent.type(screen.getByLabelText('試し実行の質問'), '旅費は？');
    await userEvent.click(screen.getByRole('button', { name: '試し実行' }));

    expect(await screen.findByLabelText('回答')).toHaveTextContent('回答です');
    expect(api.runWorkflow).toHaveBeenCalledWith('wf', '旅費は？');
    const steps = screen.getByRole('list', { name: 'ノードごとの入力と出力' });
    expect(steps).toHaveTextContent('1. 開始');
    expect(screen.getByRole('listitem', { name: 'ステップ 2: 回答' })).toHaveTextContent(
      /受け取ったもの.*送った文章: 一言で.*渡したもの.*答え: 回答です/s,
    );
  });

  it('ノードが失敗したら、そこまでの記録と、失敗したノードの理由を出す', async () => {
    vi.mocked(api.runWorkflow).mockResolvedValue({
      output: null,
      error: 'ノード「回答」: 生成AIアダプタの実行に失敗しました',
      steps: [
        { nodeId: 'start', name: '開始', type: 'start', inputs: [], outputs: [] },
        {
          nodeId: 'answer',
          name: '回答',
          type: 'llm',
          inputs: [{ label: '送った文章', value: 'x' }],
          outputs: [],
          error: '生成AIアダプタの実行に失敗しました',
        },
      ],
    });
    render(<RunPanel graphId="wf" dirty={false} />);

    await userEvent.type(screen.getByLabelText('試し実行の質問'), 'x');
    await userEvent.click(screen.getByRole('button', { name: '試し実行' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('ノード「回答」');
    expect(screen.getByRole('listitem', { name: 'ステップ 2: 回答' })).toHaveTextContent(
      '失敗: 生成AIアダプタの実行に失敗しました',
    );
    expect(screen.queryByLabelText('回答')).not.toBeInTheDocument();
  });

  it('長い値は、たたんで見せる', async () => {
    vi.mocked(api.runWorkflow).mockResolvedValue({
      output: '{"answer":"a"}',
      error: null,
      steps: [
        {
          nodeId: 'search',
          name: '検索',
          type: 'retrieval',
          inputs: [],
          outputs: [{ label: '資料', value: 'あ'.repeat(500) }],
        },
      ],
    });
    render(<RunPanel graphId="wf" dirty={false} />);

    await userEvent.type(screen.getByLabelText('試し実行の質問'), 'x');
    await userEvent.click(screen.getByRole('button', { name: '試し実行' }));

    const item = await screen.findByRole('listitem', { name: 'ステップ 1: 検索' });
    expect(item.querySelector('details')).not.toBeNull();
  });

  it('失敗したら、理由を出す', async () => {
    vi.mocked(api.runWorkflow).mockRejectedValue(new api.ApiError(502, '生成AIが失敗しました'));
    render(<RunPanel graphId="wf" dirty={false} />);

    await userEvent.type(screen.getByLabelText('試し実行の質問'), 'x');
    await userEvent.click(screen.getByRole('button', { name: '試し実行' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('生成AIが失敗しました');
  });
});
