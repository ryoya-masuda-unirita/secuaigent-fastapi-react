import { render, screen, within } from '@testing-library/react';
import type { Edge } from '@xyflow/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { MASK } from '../api/types';
import { newGraph, toFlow, type FlowNode, type TemplateId } from '../editor/model';
import { CATALOG } from '../test/catalog';
import { PropertyPanel } from './PropertyPanel';

function setup(
  nodeId: string | null,
  options: { template?: TemplateId; mutate?: (n: FlowNode) => void; wires?: Array<[string, string, string, string]> } = {},
) {
  const { nodes, edges } = toFlow(newGraph('wf-1', 'x', ['svc'], options.template ?? 'chat'));
  for (const [source, output, target, input] of options.wires ?? []) {
    const edge: Edge = { id: `${source}:${output}->${target}:${input}`, source, target, sourceHandle: `data:${output}`, targetHandle: `data:${input}` };
    edges.push(edge);
  }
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

  it('生成AI: 未接続の入力は渡さず、接続欄のチェックは表示しない', () => {
    setup('answer');
    expect(screen.getByLabelText('送る内容')).toHaveTextContent('文章は未接続');
    expect(screen.getByText('会話履歴: 未接続（渡しません）')).toBeInTheDocument();
    expect(screen.getByText('添付ファイル: 未接続（渡しません）')).toBeInTheDocument();
    expect(screen.queryByLabelText('会話履歴を渡す')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('入力にする文章')).not.toBeInTheDocument();
  });

  it('生成AI: 指示と文章の接続元をプレビューし、指示の変更を通知する', async () => {
    const { onConfigChange } = setup('answer', {
      wires: [['start', 'question', 'answer', 'text']],
      mutate: (n) => (n.data.config.instruction = '一言で答えてください'),
    });
    expect(screen.getByLabelText('送る内容')).toHaveTextContent('一言で答えてください （開始の質問）');
    await userEvent.type(screen.getByLabelText('指示'), '!');
    expect(onConfigChange).toHaveBeenLastCalledWith('answer', { instruction: '一言で答えてください!' });
  });

  it('生成AI: 接続した元質問・資料・履歴を表示し、添付は未接続とする', () => {
    setup('judge', {
      template: 'rag-check',
      wires: [
        ['answer', 'answer', 'judge', 'text'],
        ['start', 'question', 'judge', 'question'],
        ['search', 'documents', 'judge', 'documents'],
        ['start', 'history', 'judge', 'history'],
      ],
    });
    expect(screen.getByLabelText('送る内容')).toHaveTextContent('【元の質問】 （開始の質問）');
    expect(screen.getByLabelText('送る内容')).toHaveTextContent('【前のノードの出力】 （回答の答え）');
    expect(screen.getByText('資料: 検索の資料')).toBeInTheDocument();
    expect(screen.getByText('会話履歴: 開始の会話履歴')).toBeInTheDocument();
    expect(screen.getByText('添付ファイル: 未接続（渡しません）')).toBeInTheDocument();
    expect(screen.getByText(/資料と添付ファイルは同時に使えません/)).toBeInTheDocument();
  });

  it('検索: 付加情報は接続時だけ渡すことを表示する', () => {
    setup('search', { template: 'rag', wires: [['start', 'textData', 'search', 'textData']] });
    expect(screen.getByText('付加情報: 接続済み')).toBeInTheDocument();
    expect(screen.getByText('検索する文章: 未接続（空の文章）')).toBeInTheDocument();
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

    expect(screen.getByText('調べる文章: 未接続（空の文章）')).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('値'), '!');
    expect(onConfigChange).toHaveBeenLastCalledWith('check', { value: 'OK!' });
    await userEvent.selectOptions(screen.getByLabelText('条件'), 'empty');
    expect(onConfigChange).toHaveBeenLastCalledWith('check', { operator: 'empty' });
  });

  it('終了: 回答にするものに、前の生成AI と決まった文を選べる', async () => {
    const { onConfigChange } = setup('end-ok', { template: 'rag-check' });

    const select = screen.getByLabelText('回答にするもの');
    expect(select).toHaveValue('wired');
    await userEvent.selectOptions(select, 'fixed');
    expect(onConfigChange).toHaveBeenLastCalledWith('end-ok', { fixedText: '' });
  });

  it('終了: 決まった文のときは、その文を編集できる', async () => {
    const { onConfigChange } = setup('end-ng', { template: 'rag-check' });

    expect(screen.getByLabelText('回答にするもの')).toHaveValue('fixed');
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
