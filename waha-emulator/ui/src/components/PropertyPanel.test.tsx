import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { MASK } from '../api/types';
import { newGraph, toFlow, type FlowNode, type TemplateId } from '../editor/model';
import { CATALOG } from '../test/catalog';
import { PropertyPanel } from './PropertyPanel';

function setup(
  nodeId: string | null,
  options: { template?: TemplateId; mutate?: (n: FlowNode) => void } = {},
) {
  const { nodes, edges } = toFlow(newGraph('wf-1', 'x', ['svc'], options.template ?? 'chat'));
  const node = nodeId ? (nodes.find((n) => n.id === nodeId) ?? null) : null;
  if (node) options.mutate?.(node);
  const onLabelChange = vi.fn();
  const onConfigChange = vi.fn();
  const onDelete = vi.fn();
  render(
    <PropertyPanel
      node={node}
      nodes={nodes}
      edges={edges}
      catalog={CATALOG}
      onLabelChange={onLabelChange}
      onConfigChange={onConfigChange}
      onDelete={onDelete}
    />,
  );
  return { onLabelChange, onConfigChange, onDelete };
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
    expect(
      within(select).getByRole('option', { name: /線でつながった前のノード（開始）の出力/ }),
    ).toBeInTheDocument();
    expect(within(select).getByRole('option', { name: '開始の質問' })).toBeInTheDocument();
  });

  it('生成AI: 指示を変えると通知し、送る内容のプレビューに出す', async () => {
    const { onConfigChange } = setup('answer', {
      mutate: (n) => (n.data.config.instruction = '一言で答えてください'),
    });

    expect(screen.getByLabelText('送る内容')).toHaveTextContent(
      '一言で答えてください （開始の質問）',
    );
    await userEvent.type(screen.getByLabelText('指示'), '!');

    expect(onConfigChange).toHaveBeenLastCalledWith('answer', {
      instruction: '一言で答えてください!',
    });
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

  it('生成AI: 接続先の VENDOR を選ぶと、その VENDOR の既定値で接続を埋める', async () => {
    const { onConfigChange } = setup('answer');

    expect(screen.getByLabelText('VENDOR')).toHaveValue('Echo');
    await userEvent.selectOptions(screen.getByLabelText('VENDOR'), 'Bedrock');

    expect(onConfigChange).toHaveBeenLastCalledWith('answer', {
      properties: {
        VENDOR: 'Bedrock',
        URL: 'https://bedrock.example/anthropic',
        API_KEY: '${BEDROCK_API_KEY}',
        MODEL_NAME: 'anthropic.claude-haiku-4-5',
      },
    });
  });

  it('生成AI: 接続先の欄は、詳細設定には出さない', () => {
    setup('answer', {
      mutate: (n) => (n.data.config.properties = { VENDOR: 'Echo', URL: 'x', TEMPERATURE: '0.2' }),
    });

    const advanced = within(screen.getByRole('region', { name: '詳細設定' }));
    expect(advanced.getByLabelText('TEMPERATUREの値')).toHaveValue('0.2');
    expect(advanced.queryByLabelText('URLの値')).not.toBeInTheDocument();
  });

  it('生成AI: 候補にない VENDOR は、詳細設定で URL などを直せる', () => {
    setup('answer', {
      mutate: (n) => (n.data.config.properties = { VENDOR: 'VertexAI', URL: 'https://v' }),
    });

    const advanced = within(screen.getByRole('region', { name: '詳細設定' }));
    expect(advanced.getByLabelText('URLの値')).toHaveValue('https://v');
    expect(advanced.getByLabelText('VENDORの値')).toHaveValue('VertexAI');
  });

  it('生成AI: ID で書いた VENDOR も、候補の欄で編集できる', () => {
    setup('answer', {
      mutate: (n) =>
        (n.data.config.properties = {
          VENDOR: '97',
          URL: 'https://b',
          API_KEY: '${X}',
          MODEL_NAME: 'm',
        }),
    });

    expect(screen.getByLabelText('VENDOR')).toHaveValue('Bedrock');
    expect(screen.getByLabelText('URL')).toHaveValue('https://b');
  });

  it('生成AI: 伏せた API キーは「設定済み」と出す', () => {
    setup('answer', {
      mutate: (n) =>
        (n.data.config.properties = {
          VENDOR: 'Bedrock',
          URL: 'https://x',
          API_KEY: MASK,
          MODEL_NAME: 'm',
        }),
    });

    expect(screen.getByText('設定済み（保存済みの値を使います）')).toBeInTheDocument();
  });

  it('開始ノードは削除できず、理由を出す。ほかのノードは削除ボタンで通知する', async () => {
    setup('start');
    expect(
      screen.getAllByLabelText('開始ノードは 1 つ必要なため、消せません').length,
    ).toBeGreaterThan(0);
    expect(screen.queryByRole('button', { name: 'このノードを削除' })).not.toBeInTheDocument();
  });

  it('削除ボタンで、ノードの削除を通知する', async () => {
    const { onDelete } = setup('answer');

    await userEvent.click(screen.getByRole('button', { name: 'このノードを削除' }));

    expect(onDelete).toHaveBeenCalledWith('answer');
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

  it('埋め込みノードは、何をするか・登録方法・分割文字数と、埋め込み・ベクトル DB の接続先を出す', async () => {
    const { onConfigChange } = setup('embed', { template: 'learn' });

    expect(screen.getByLabelText('何をするか')).toHaveValue('learn');
    expect(screen.getByLabelText('登録方法')).toHaveValue('new');
    expect(screen.getByLabelText('既定の分割文字数')).toHaveValue(1000);
    expect(
      within(screen.getByRole('list', { name: '出力の一覧' })).getByText(/ファイル ID・パート ID の TSV/),
    ).toBeInTheDocument();
    const connection = within(screen.getByRole('region', { name: '接続先' }));
    expect(connection.getByText('埋め込みの VENDOR')).toBeInTheDocument();
    expect(connection.getByText('ベクトル DB（VDB_VENDOR）')).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText('登録方法'), 'add');
    expect(onConfigChange).toHaveBeenLastCalledWith('embed', { registerMode: 'add' });
    await userEvent.selectOptions(screen.getByLabelText('何をするか'), 'delete');
    expect(onConfigChange).toHaveBeenLastCalledWith('embed', { operation: 'delete' });
  });

  it('削除の埋め込みノードは、登録方法・分割文字数を出さない', () => {
    setup('embed', { template: 'delete' });

    expect(screen.getByLabelText('何をするか')).toHaveValue('delete');
    expect(screen.queryByLabelText('登録方法')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('既定の分割文字数')).not.toBeInTheDocument();
    expect(screen.getByText(/パート ID の文書を、ベクトル DB から消します/)).toBeInTheDocument();
  });

  it('学習のワークフローの開始は、ファイルとパラメータを受け取ることを出す', () => {
    setup('start', { template: 'learn' });
    const outputs = within(screen.getByRole('list', { name: '出力の一覧' }));
    expect(outputs.getByText(/file スロット/)).toBeInTheDocument();
    expect(outputs.getByText('パラメータ')).toBeInTheDocument();
    expect(outputs.queryByText('textData')).not.toBeInTheDocument();
  });

  it('学習のワークフローの終了は、設定を持たず、埋め込みの結果をそのまま返す', () => {
    setup('end', { template: 'sync' });

    expect(screen.queryByLabelText('回答にするもの')).not.toBeInTheDocument();
    expect(screen.getByText(/埋め込みの結果（同期の結果）を、そのまま SecuAiGent/)).toBeInTheDocument();
  });
});
