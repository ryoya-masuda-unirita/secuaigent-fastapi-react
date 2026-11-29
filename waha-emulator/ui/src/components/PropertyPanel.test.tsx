import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { MASK, type PropertyCatalog } from '../api/types';
import { CONNECTION_PRESETS, newGraph, toFlow, type FlowNode, type TemplateId } from '../editor/model';
import { PropertyPanel } from './PropertyPanel';

const CATALOG: PropertyCatalog = {
  generativeAi: [
    { name: 'API_KEY', secret: true },
    { name: 'MODEL_NAME', secret: false },
    { name: 'TEMPERATURE', secret: false },
  ],
  retrieval: [{ name: 'VDB_TABLE_NAME', secret: false }],
};

function setup(
  nodeId: string | null,
  options: { template?: TemplateId; mutate?: (n: FlowNode) => void } = {},
) {
  const { nodes, edges } = toFlow(newGraph('wf-1', 'x', ['svc'], options.template ?? 'chat'));
  const node = nodeId ? (nodes.find((n) => n.id === nodeId) ?? null) : null;
  if (node) options.mutate?.(node);
  const onLabelChange = vi.fn();
  const onConfigChange = vi.fn();
  render(
    <PropertyPanel
      node={node}
      nodes={nodes}
      edges={edges}
      catalog={CATALOG}
      onLabelChange={onLabelChange}
      onConfigChange={onConfigChange}
    />,
  );
  return { onLabelChange, onConfigChange };
}

describe('PropertyPanel', () => {
  it('ノードを選んでいないときは、案内を出す', () => {
    setup(null);

    expect(screen.getByText(/ノードを選ぶと/)).toBeInTheDocument();
  });

  it('開始ノードは、出力の 4 つ（質問・添付ファイル・会話履歴・textData）を説明付きで出す', () => {
    setup('start');

    const outputs = within(screen.getByRole('list', { name: '出力の一覧' }));
    for (const name of ['質問', '添付ファイル', '会話履歴', 'textData']) {
      expect(outputs.getByText(name)).toBeInTheDocument();
    }
    expect(outputs.getByText(/ライブラリ作成・ツール・アクセストークン/)).toBeInTheDocument();
    expect(screen.getByRole('region', { name: '入力' })).toBeInTheDocument();
  });

  it.each([
    ['chat', 'answer'],
    ['rag-check', 'search'],
    ['rag-check', 'check'],
    ['chat', 'end'],
  ] as const)('ひな形 %s のノード %s にも、入力・出力の欄がある', (template, id) => {
    setup(id, { template });

    expect(screen.getByRole('region', { name: '入力' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: '出力' })).toBeInTheDocument();
  });

  it('生成AI: 入力にする文章の既定は、線でつながった前のノード', () => {
    setup('answer');

    const select = screen.getByLabelText('入力にする文章');
    expect(select).toHaveValue('');
    expect(within(select).getByRole('option', { name: /線でつながった前のノード（開始）の出力/ })).toBeInTheDocument();
    expect(within(select).getByRole('option', { name: '開始の質問' })).toBeInTheDocument();
  });

  it('生成AI: 指示を変えると通知し、送る内容のプレビューに出す', async () => {
    const { onConfigChange } = setup('answer', {
      mutate: (n) => (n.data.config.instruction = '一言で答えてください'),
    });

    expect(screen.getByLabelText('送る内容')).toHaveTextContent('一言で答えてください （開始の質問）');
    await userEvent.type(screen.getByLabelText('指示'), '!');

    expect(onConfigChange).toHaveBeenLastCalledWith('answer', { instruction: '一言で答えてください!' });
  });

  it('生成AI: 入力が開始の質問なら「元の質問も渡す」は押せない', () => {
    setup('answer');

    expect(screen.getByLabelText('元の質問も渡す')).toBeDisabled();
  });

  it('生成AI: 2 つ目の生成AI では「元の質問も渡す」を選べ、プレビューに見出しが出る', async () => {
    const { onConfigChange } = setup('judge', {
      template: 'rag-check',
      mutate: (n) => (n.data.config.includeQuestion = true),
    });

    expect(screen.getByLabelText('元の質問も渡す')).toBeEnabled();
    expect(screen.getByLabelText('送る内容')).toHaveTextContent('【元の質問】');
    await userEvent.click(screen.getByLabelText('会話履歴を渡す'));
    expect(onConfigChange).toHaveBeenLastCalledWith('judge', { includeHistory: true });
    // 資料を使って答える（RAG）ときは、アダプターが添付ファイルを受け取らない
    expect(screen.getByLabelText('添付ファイルを渡す')).toBeDisabled();
  });

  it('生成AI: 検索を素通りしてきた文章が質問そのものなら「元の質問も渡す」は押せない', () => {
    setup('answer', { template: 'rag' });

    expect(screen.getByLabelText('元の質問も渡す')).toBeDisabled();
  });

  it('生成AI: 前に検索があれば、その資料を使うと出す', () => {
    setup('answer', { template: 'rag' });

    expect(screen.getByText(/検索「検索」の資料を使って/)).toBeInTheDocument();
  });

  it('生成AI: 入力にする文章を選ぶと source を、前のノードに戻すと null を通知する', async () => {
    const { onConfigChange } = setup('judge', { template: 'rag-check' });

    await userEvent.selectOptions(screen.getByLabelText('入力にする文章'), 'start');
    expect(onConfigChange).toHaveBeenLastCalledWith('judge', { source: 'start' });
    await userEvent.selectOptions(screen.getByLabelText('入力にする文章'), '');
    expect(onConfigChange).toHaveBeenLastCalledWith('judge', { source: null });
  });

  it('生成AI: 接続先のひな形を選ぶと、接続の設定をまとめて埋める', async () => {
    const { onConfigChange } = setup('answer');

    expect(screen.getByLabelText('接続先のひな形')).toHaveValue('echo');
    await userEvent.selectOptions(screen.getByLabelText('接続先のひな形'), 'bedrock');

    const bedrock = CONNECTION_PRESETS.find((p) => p.id === 'bedrock');
    expect(onConfigChange).toHaveBeenLastCalledWith('answer', { properties: bedrock?.properties });
  });

  it('生成AI: 伏せた秘密の値は「保存済みの値を使います」と出す', () => {
    setup('answer', {
      mutate: (n) => (n.data.config.properties = { API_KEY: MASK }),
    });

    expect(screen.getByText('保存済みの値を使います')).toBeInTheDocument();
    expect(screen.getByLabelText('接続先のひな形')).toHaveValue('');
  });

  it('条件分岐: 条件と値を変えると通知する。空では値の欄を出さない', async () => {
    const { onConfigChange } = setup('check', { template: 'rag-check' });

    expect(screen.getByLabelText('調べる文章')).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('値'), '!');
    expect(onConfigChange).toHaveBeenLastCalledWith('check', { value: 'OK!' });
    await userEvent.selectOptions(screen.getByLabelText('条件'), 'empty');
    expect(onConfigChange).toHaveBeenLastCalledWith('check', { operator: 'empty' });
  });

  it('終了: 回答にするものに、前の生成AI と決まった文を選べる', async () => {
    const { onConfigChange } = setup('end-ok', { template: 'rag-check' });

    const select = screen.getByLabelText('回答にするもの');
    expect(select).toHaveValue('answer');
    await userEvent.selectOptions(select, '__fixed__');
    expect(onConfigChange).toHaveBeenLastCalledWith('end-ok', { fixedText: '', source: null });
  });

  it('終了: 決まった文のときは、その文を編集できる', async () => {
    const { onConfigChange } = setup('end-ng', { template: 'rag-check' });

    expect(screen.getByLabelText('回答にするもの')).toHaveValue('__fixed__');
    await userEvent.type(screen.getByLabelText('決まった文'), '。');
    expect(onConfigChange).toHaveBeenLastCalledWith('end-ng', {
      fixedText: '根拠となる文書が見つからず、お答えできません。',
    });
  });

  it('名前を変えると通知する', async () => {
    const { onLabelChange } = setup('answer');

    await userEvent.type(screen.getByLabelText('ノードの名前'), '2');
    expect(onLabelChange).toHaveBeenLastCalledWith('answer', '生成AI2');
  });
});
