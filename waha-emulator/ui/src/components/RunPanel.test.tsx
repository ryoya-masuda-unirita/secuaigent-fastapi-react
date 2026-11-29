import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import type { RunResult } from '../api/types';
import { answerOf } from '../editor/answer';
import { RunPanel } from './RunPanel';

const OK_RESULT: RunResult = {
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
};

function setup(props: Partial<Parameters<typeof RunPanel>[0]> = {}) {
  const handlers = { onRun: vi.fn(), onClose: vi.fn(), onSelectNode: vi.fn() };
  render(
    <RunPanel dirty={false} running={false} result={null} error={null} {...handlers} {...props} />,
  );
  return handlers;
}

describe('answerOf', () => {
  it('回答の JSON なら本文を取り出す', () => {
    expect(answerOf('{"answer":"こんにちは","references":[]}')).toBe('こんにちは');
  });

  it('JSON でなければ、そのまま返す', () => {
    expect(answerOf('本文だけ')).toBe('本文だけ');
  });
});

describe('RunPanel', () => {
  it('質問が空のあいだは押せず、入れると質問を通知する', async () => {
    const { onRun } = setup();
    expect(screen.getByRole('button', { name: '試し実行' })).toBeDisabled();

    await userEvent.type(screen.getByLabelText('試し実行の質問'), '旅費は？');
    await userEvent.click(screen.getByRole('button', { name: '試し実行' }));

    expect(onRun).toHaveBeenCalledWith('旅費は？');
  });

  it('未保存の変更があるときは「保存して試し実行」にし、理由を出す', () => {
    setup({ dirty: true });

    expect(screen.getByRole('button', { name: '保存して試し実行' })).toBeInTheDocument();
    expect(screen.getByText(/保存してから動かします/)).toBeInTheDocument();
  });

  it('実行中は押せない', () => {
    setup({ running: true });

    expect(screen.getByRole('button', { name: '実行中…' })).toBeDisabled();
  });

  it('回答と、ノードごとの入力・出力を、動いた順に出す', () => {
    setup({ result: OK_RESULT });

    expect(screen.getByLabelText('回答')).toHaveTextContent('回答です');
    const steps = screen.getByRole('list', { name: 'ノードごとの入力と出力' });
    expect(steps).toHaveTextContent('1.開始');
    expect(screen.getByRole('listitem', { name: 'ステップ 2: 回答' })).toHaveTextContent(
      /受け取ったもの.*送った文章: 一言で.*渡したもの.*答え: 回答です/s,
    );
  });

  it('記録のノード名を押すと、そのノードを選ぶ', async () => {
    const { onSelectNode } = setup({ result: OK_RESULT });

    await userEvent.click(screen.getByRole('button', { name: /回答（生成AI）/ }));

    expect(onSelectNode).toHaveBeenCalledWith('answer');
  });

  it('ノードが失敗したら、そこまでの記録と、失敗したノードの理由を出す', () => {
    setup({
      result: {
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
      },
    });

    expect(screen.getByRole('alert')).toHaveTextContent('ノード「回答」');
    expect(screen.getByRole('listitem', { name: 'ステップ 2: 回答' })).toHaveTextContent(
      '失敗: 生成AIアダプタの実行に失敗しました',
    );
    expect(screen.queryByLabelText('回答')).not.toBeInTheDocument();
  });

  it('長い値は、たたんで見せる', () => {
    setup({
      result: {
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
      },
    });

    const item = screen.getByRole('listitem', { name: 'ステップ 1: 検索' });
    expect(item.querySelector('details')).not.toBeNull();
  });

  it('呼び出しが失敗したら、理由を出す', () => {
    setup({ error: '生成AIが失敗しました' });

    expect(screen.getByRole('alert')).toHaveTextContent('生成AIが失敗しました');
  });

  it('閉じるボタンで通知する', async () => {
    const { onClose } = setup();

    await userEvent.click(screen.getByRole('button', { name: '試し実行を閉じる' }));

    expect(onClose).toHaveBeenCalled();
  });
});
