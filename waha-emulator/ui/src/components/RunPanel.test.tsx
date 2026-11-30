import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import type { RunResult } from '../api/types';
import { answerOf, imageExplanationsOf } from '../editor/answer';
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

    expect(onRun).toHaveBeenCalledWith({ question: '旅費は？', attachment: null, history: [] });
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

  it('添付ファイルを選ぶと名前と大きさを出し、試し実行で一緒に送る。外せる', async () => {
    const { onRun } = setup();
    const file = new File(['abc'], 'shapes.png', { type: 'image/png' });

    await userEvent.upload(screen.getByLabelText('試し実行の添付ファイル'), file);
    expect(screen.getByLabelText('選んだ添付ファイル')).toHaveTextContent('shapes.png（image/png、3 B）');
    await userEvent.type(screen.getByLabelText('試し実行の質問'), '何の絵？');
    await userEvent.click(screen.getByRole('button', { name: '試し実行' }));

    expect(onRun).toHaveBeenCalledWith({ question: '何の絵？', attachment: file, history: [] });
    await userEvent.click(screen.getByRole('button', { name: '添付ファイルを外す' }));
    expect(screen.queryByLabelText('選んだ添付ファイル')).not.toBeInTheDocument();
  });

  it('20 MB を超えるファイルは選ばず、理由を出す', async () => {
    setup();
    const file = new File(['x'], 'big.pdf', { type: 'application/pdf' });
    Object.defineProperty(file, 'size', { value: 20 * 1024 * 1024 + 1 });

    await userEvent.upload(screen.getByLabelText('試し実行の添付ファイル'), file);

    expect(screen.getByRole('alert')).toHaveTextContent('20 MB までのファイルを選んでください');
    expect(screen.queryByLabelText('選んだ添付ファイル')).not.toBeInTheDocument();
  });

  it('送れないファイルを選び直すと、前のファイルも外れる。空のファイルも選ばない', async () => {
    const { onRun } = setup();
    const input = screen.getByLabelText('試し実行の添付ファイル');

    await userEvent.upload(input, new File(['abc'], 'a.png', { type: 'image/png' }));
    await userEvent.upload(input, new File([], 'empty.txt', { type: 'text/plain' }));

    expect(screen.getByRole('alert')).toHaveTextContent('empty.txt は空です');
    expect(screen.queryByLabelText('選んだ添付ファイル')).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('試し実行の質問'), 'x');
    await userEvent.click(screen.getByRole('button', { name: '試し実行' }));
    expect(onRun).toHaveBeenCalledWith({ question: 'x', attachment: null, history: [] });
    // 選び直すと、理由は消える
    await userEvent.upload(input, new File(['abc'], 'b.png', { type: 'image/png' }));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('会話履歴を全部消しても、欄は開いたまま', async () => {
    setup();

    await userEvent.click(screen.getByText(/会話履歴（0 件）/));
    await userEvent.click(screen.getByRole('button', { name: '発言を足す' }));
    await userEvent.click(screen.getByRole('button', { name: '会話履歴 1 を消す' }));

    expect(screen.getByText(/会話履歴（0 件）/).closest('details')).toHaveAttribute('open');
  });

  it('会話履歴の発言を足して書くと、役割と本文を送る。役割は交互に並ぶ', async () => {
    const { onRun } = setup();

    await userEvent.click(screen.getByText(/会話履歴（0 件）/));
    await userEvent.click(screen.getByRole('button', { name: '発言を足す' }));
    await userEvent.click(screen.getByRole('button', { name: '発言を足す' }));
    await userEvent.type(screen.getByLabelText('会話履歴 1 の本文'), '私は田中です');
    await userEvent.type(screen.getByLabelText('会話履歴 2 の本文'), 'こんにちは、田中さん');
    await userEvent.type(screen.getByLabelText('試し実行の質問'), '私の名前は？');
    await userEvent.click(screen.getByRole('button', { name: '試し実行' }));

    expect(onRun).toHaveBeenCalledWith({
      question: '私の名前は？',
      attachment: null,
      history: [
        { role: 'USER', content: '私は田中です' },
        { role: 'ASSISTANT', content: 'こんにちは、田中さん' },
      ],
    });
  });

  it('添付・会話履歴を受け取る生成AI がなければ、注意を出す', async () => {
    setup({ receivers: { attachment: false, history: false } });

    await userEvent.upload(
      screen.getByLabelText('試し実行の添付ファイル'),
      new File(['x'], 'a.txt', { type: 'text/plain' }),
    );
    await userEvent.click(screen.getByText(/会話履歴（0 件）/));
    await userEvent.click(screen.getByRole('button', { name: '発言を足す' }));
    await userEvent.type(screen.getByLabelText('会話履歴 1 の本文'), 'x');

    expect(screen.getByText(/添付ファイルを受け取る生成AI ノードがありません/)).toBeInTheDocument();
    expect(screen.getByText(/会話履歴を受け取る生成AI ノードがありません/)).toBeInTheDocument();
  });

  it('受け取る生成AI があれば、注意を出さない', async () => {
    setup({ receivers: { attachment: true, history: true } });

    await userEvent.upload(
      screen.getByLabelText('試し実行の添付ファイル'),
      new File(['x'], 'a.txt', { type: 'text/plain' }),
    );

    expect(screen.queryByText(/受け取る生成AI ノードがありません/)).not.toBeInTheDocument();
  });

  it('回答に画像説明があれば出す', () => {
    setup({
      result: {
        output: JSON.stringify({
          answer: '赤い円です',
          imageExplanations: [{ type: 2, caption: '赤い円と青い四角', sourceHint: 'PDFの1ページ目.png' }],
        }),
        error: null,
        steps: [],
      },
    });

    expect(screen.getByLabelText('画像説明')).toHaveTextContent(
      /画像説明（1 件）.*PDFの1ページ目.png: 赤い円と青い四角/s,
    );
  });
});

describe('imageExplanationsOf', () => {
  it('形の合う画像説明だけを取り出す', () => {
    const output = JSON.stringify({
      answer: 'a',
      imageExplanations: [{ type: 1, caption: 'c', sourceHint: 's' }, { caption: 1 }],
    });

    expect(imageExplanationsOf(output)).toEqual([{ type: 1, caption: 'c', sourceHint: 's' }]);
  });

  it('JSON でない・画像説明がないときは空', () => {
    expect(imageExplanationsOf('本文だけ')).toEqual([]);
    expect(imageExplanationsOf('{"answer":"a"}')).toEqual([]);
  });

  it('学習は、ファイルか filepath があれば押せ、確かめてから file・splitLength・filepath を通知する', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
    const { onRun } = setup({ kind: 'learn', serviceIds: ['kb-learn'] });
    const run = screen.getByRole('button', { name: '試し実行' });
    expect(run).toBeDisabled();
    expect(screen.getByText(/実際のベクトル DB を変えます/)).toBeInTheDocument();
    expect(screen.queryByLabelText('試し実行の質問')).not.toBeInTheDocument();

    const file = new File(['規程'], 'rule.txt', { type: 'text/plain' });
    await userEvent.upload(screen.getByLabelText('学習するファイル'), file);
    await userEvent.type(screen.getByLabelText('filepath（参照元）'), '/mnt/file-server/hr');
    await userEvent.type(screen.getByLabelText('splitLength（分割文字数）'), '500');
    await userEvent.click(run);

    expect(confirm).toHaveBeenCalled();
    expect(onRun).toHaveBeenCalledWith({
      file,
      splitLength: '500',
      filepath: '/mnt/file-server/hr',
    });
    confirm.mockRestore();
  });

  it('学習・削除の確認でやめると、送らない', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    const { onRun } = setup({ kind: 'delete', serviceIds: ['kb-delete'] });

    await userEvent.type(screen.getByLabelText('削除するパート ID'), 'p-1');
    await userEvent.click(screen.getByRole('button', { name: '試し実行' }));

    expect(onRun).not.toHaveBeenCalled();
    confirm.mockRestore();
  });

  it('削除は、1 行ずつのパート ID を通知する', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
    const { onRun } = setup({ kind: 'delete', serviceIds: ['kb-delete'] });

    await userEvent.type(screen.getByLabelText('削除するパート ID'), 'p-1{enter}{enter} p-2 ');
    await userEvent.click(screen.getByRole('button', { name: '試し実行' }));

    expect(onRun).toHaveBeenCalledWith({ partIds: ['p-1', 'p-2'] });
    confirm.mockRestore();
  });

  it('同期は、確かめずに start・end を通知し、結果の TSV を表で出す', async () => {
    const confirm = vi.spyOn(window, 'confirm');
    const { onRun } = setup({
      kind: 'sync',
      serviceIds: ['kb-sync'],
      result: {
        output: '"/docs/a.md"\t"p-1"\t"f-1"\r\n"/docs/b.md"\t"p-2"\t"f-2"\r\n',
        error: null,
        steps: [],
        serviceId: 'kb-sync',
      },
    });

    await userEvent.click(screen.getByRole('button', { name: '試し実行' }));

    expect(confirm).not.toHaveBeenCalled();
    expect(onRun).toHaveBeenCalledWith({ start: '0', end: '100' });
    const table = screen.getByRole('table', { name: '結果' });
    expect(within(table).getByText('/docs/a.md')).toBeInTheDocument();
    expect(within(table).getByText('f-2')).toBeInTheDocument();
    expect(screen.getByText('同期の結果（2 行）')).toBeInTheDocument();
    confirm.mockRestore();
  });

  it('サービス ID がすべて末尾 * なら、接尾辞を入れるまで押せず、接尾辞も通知する', async () => {
    const { onRun } = setup({ kind: 'sync', serviceIds: ['kb-sync-*'] });
    const run = screen.getByRole('button', { name: '試し実行' });
    expect(run).toBeDisabled();
    expect(screen.getByText(/サービス ID kb-sync-<接尾辞> として呼びます/)).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText('接尾辞'), 'HR');
    expect(run).toBeDisabled();
    await userEvent.clear(screen.getByLabelText('接尾辞'));
    await userEvent.type(screen.getByLabelText('接尾辞'), 'hr');
    await userEvent.click(run);

    expect(onRun).toHaveBeenCalledWith({ start: '0', end: '100', suffix: 'hr' });
  });
});
