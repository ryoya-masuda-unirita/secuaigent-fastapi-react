import type { Edge } from '@xyflow/react';
import { describe, expect, it } from 'vitest';

import type { GraphData, LegacyGraphData, NodeType, VendorSpec } from '../api/types';
import {
  RAG_CHECK_NG_TEXT,
  addConnected,
  addNode,
  applyVendor,
  canAddNode,
  convertLegacy,
  envReferenceName,
  findVendor,
  insertOnEdge,
  nodeIdsInMessage,
  planConnection,
  removeNodes,
  runInputReceivers,
  edgeLabel,
  fromFlow,
  isDirty,
  newGraph,
  POLISH_DRAFT_INSTRUCTION,
  POLISH_INSTRUCTION,
  normalize,
  previousNode,
  promptPreview,
  sourceOptions,
  toFlow,
  upstreamRetrievalNodes,
  vendorOwnedNames,
  type FlowNode,
  hasPlainAnswerNode,
} from './model';

const edge = (source: string, target: string, sourceHandle?: string): Edge => ({
  id: `${source}${sourceHandle ? `:${sourceHandle}` : ''}->${target}`,
  source,
  target,
  sourceHandle: sourceHandle ?? null,
});

function node(id: string, type: NodeType): FlowNode {
  return { ...addNode([], type, { x: 0, y: 0 }), id };
}

describe('toFlow / fromFlow', () => {
  it.each(['chat', 'polish', 'rag', 'rag-check'] as const)(
    'ひな形「%s」は、キャンバスを経由しても、定義の内容が変わらない',
    (template) => {
      const graph = normalize(newGraph('wf-1', '社内QA', ['svc'], template));
      const { nodes, edges } = toFlow(graph);

      expect(fromFlow(graph, nodes, edges)).toEqual(graph);
    },
  );

  it('版 3 で保存し、種類ごとに使う項目だけを送る', () => {
    const graph = normalize(newGraph('wf-1', 'x', ['svc'], 'rag-check'));
    const config = (id: string) => graph.nodes.find((n) => n.id === id)?.config;

    expect(graph.version).toBe(3);
    expect(config('start')).toEqual({});
    expect(Object.keys(config('answer') ?? {}).sort()).toEqual([
      'includeAttachment',
      'includeHistory',
      'includeQuestion',
      'instruction',
      'properties',
    ]);
    expect(Object.keys(config('search') ?? {})).toEqual(['properties']);
    expect(config('check')).toEqual({ operator: 'equals', value: 'OK' });
    expect(config('end-ok')).toEqual({ source: 'answer' });
    expect(config('end-ng')).toEqual({ fixedText: RAG_CHECK_NG_TEXT });
  });

  it('ひな形「下書き → 推敲」は、下書きの答えを推敲が元の質問と見比べて直す', () => {
    const graph = normalize(newGraph('wf-1', 'x', ['svc'], 'polish'));
    const config = (id: string) => graph.nodes.find((n) => n.id === id)?.config;

    expect(graph.edges).toEqual([
      { source: 'start', target: 'draft' },
      { source: 'draft', target: 'polish' },
      { source: 'polish', target: 'end' },
    ]);
    expect(config('draft')?.instruction).toBe(POLISH_DRAFT_INSTRUCTION);
    expect(config('polish')).toMatchObject({ instruction: POLISH_INSTRUCTION, includeQuestion: true });
  });

  it('条件が「空」の条件分岐は、値を送らない', () => {
    const graph = newGraph('wf-1', 'x', ['svc'], 'rag-check');
    const { nodes, edges } = toFlow(graph);
    const check = nodes.find((n) => n.id === 'check') as FlowNode;
    check.data.config = { ...check.data.config, operator: 'empty' };

    const saved = fromFlow(graph, nodes, edges).nodes.find((n) => n.id === 'check');
    expect(saved?.config).toEqual({ operator: 'empty' });
  });

  it('前に来なくなった入力元は、保存しない（直前のノードに戻る）', () => {
    const graph = newGraph('wf-1', 'x', ['svc'], 'rag-check');
    const { nodes, edges } = toFlow(graph);
    const judge = nodes.find((n) => n.id === 'judge') as FlowNode;
    // 自分より後ろの終了は、入力元に選べない
    judge.data.config = { ...judge.data.config, source: 'end-ok' };

    const saved = fromFlow(graph, nodes, edges).nodes.find((n) => n.id === 'judge');
    expect(saved?.config).not.toHaveProperty('source');
  });

  it('決まった文があれば、終了の入力元は送らない', () => {
    const graph = newGraph('wf-1', 'x', ['svc']);
    const { nodes, edges } = toFlow(graph);
    const end = nodes.find((n) => n.id === 'end') as FlowNode;
    end.data.config = { source: 'answer', fixedText: '固定' };

    const saved = fromFlow(graph, nodes, edges).nodes.find((n) => n.id === 'end');
    expect(saved?.config).toEqual({ fixedText: '固定' });
  });

  it('保存済みの接続に、既定の Echo の値を混ぜない', () => {
    const graph: GraphData = {
      ...newGraph('wf-1', 'x', ['svc']),
    };
    graph.nodes[1].config = { instruction: 'a', properties: { VENDOR: 'Bedrock' } };

    expect(toFlow(graph).nodes[1].data.config.properties).toEqual({ VENDOR: 'Bedrock' });
  });

  it('動かした位置の小数を、整数にそろえて定義に戻す', () => {
    const graph = newGraph('wf-1', 'x', ['svc']);
    const { nodes, edges } = toFlow(graph);
    nodes[0].position = { x: 10.4, y: 20.6 };

    expect(fromFlow(graph, nodes, edges).nodes[0].position).toEqual({ x: 10, y: 21 });
  });

  it('名前を変えると未保存になる', () => {
    const graph = normalize(newGraph('wf-1', 'x', ['svc']));
    expect(isDirty(graph, { ...graph, name: 'y' })).toBe(true);
    expect(isDirty(graph, structuredClone(graph))).toBe(false);
  });
});

describe('newGraph（ひな形）', () => {
  it('普通のチャットは、開始 → 生成AI → 終了で、会話履歴・添付を渡す', () => {
    const graph = newGraph('wf', 'x', ['svc']);

    expect(graph.nodes.map((n) => n.type)).toEqual(['start', 'llm', 'end']);
    expect(graph.nodes[1].config).toMatchObject({ includeHistory: true, includeAttachment: true });
    expect(graph.edges).toEqual([
      { source: 'start', target: 'answer' },
      { source: 'answer', target: 'end' },
    ]);
  });

  it('RAG チャットは、開始 → 検索 → 生成AI → 終了', () => {
    const graph = newGraph('wf', 'x', ['svc'], 'rag');

    expect(graph.nodes.map((n) => n.type)).toEqual(['start', 'retrieval', 'llm', 'end']);
  });

  it('根拠チェック付き RAG は、条件分岐の「はい」「いいえ」に終了が 1 つずつ', () => {
    const graph = newGraph('wf', 'x', ['svc'], 'rag-check');

    expect(graph.edges.filter((e) => e.source === 'check')).toEqual([
      { source: 'check', target: 'end-ok', sourceHandle: 'true' },
      { source: 'check', target: 'end-ng', sourceHandle: 'false' },
    ]);
  });
});

describe('convertLegacy', () => {
  it('版 1 の鎖を、版 3 に変換する（会話履歴は渡す。検索があるので添付は渡さない）', () => {
    const legacy: LegacyGraphData = {
      version: 1,
      id: 'wf-1',
      name: '社内QA',
      serviceIds: ['svc'],
      nodes: [
        { id: 'start', type: 'start', position: { x: 0, y: 0 } },
        { id: 'ret', type: 'retrieval', position: { x: 1, y: 0 }, properties: { VDB_URL: 'u' } },
        {
          id: 'gen',
          type: 'generative-ai',
          position: { x: 2, y: 0 },
          properties: { VENDOR: 'Echo' },
        },
        { id: 'end', type: 'end', position: { x: 3, y: 0 } },
      ],
      edges: [
        { source: 'start', target: 'ret' },
        { source: 'ret', target: 'gen' },
        { source: 'gen', target: 'end' },
      ],
    };

    const graph = convertLegacy(legacy);

    expect(graph.version).toBe(3);
    expect(graph.nodes.map((n) => n.type)).toEqual(['start', 'retrieval', 'llm', 'end']);
    expect(graph.nodes[1].config).toEqual({ properties: { VDB_URL: 'u' } });
    expect(graph.nodes[2].config).toEqual({
      instruction: '',
      properties: { VENDOR: 'Echo' },
      includeQuestion: false,
      includeHistory: true,
      includeAttachment: false,
    });
    expect(hasPlainAnswerNode(legacy)).toBe(false);
    legacy.nodes[2].outputType = 2;
    expect(hasPlainAnswerNode(legacy)).toBe(true);
    expect(graph.nodes[3].config).toEqual({});
    expect(graph.edges).toHaveLength(3);
  });
});

describe('canAddNode', () => {
  it('開始ノードは足せず、ほかは足せる', () => {
    expect(canAddNode('start').ok).toBe(false);
    expect(canAddNode('llm').ok).toBe(true);
    expect(canAddNode('end').ok).toBe(true);
  });
});

describe('planConnection', () => {
  const nodes = [
    node('start', 'start'),
    node('a', 'llm'),
    node('b', 'llm'),
    node('br', 'branch'),
    node('end', 'end'),
  ];
  const ids = (edges: Edge[]) => edges.map((e) => e.id).sort();

  it('まだ線のない出口から、線のない入口へは引ける', () => {
    const plan = planConnection(nodes, [], { source: 'start', target: 'a' });
    expect(plan.ok && ids(plan.edges)).toEqual(['start->a']);
    expect(plan.ok && plan.replaced).toEqual([]);
  });

  it('線がある出口から引き直すと、古い線を置き換える', () => {
    const plan = planConnection(nodes, [edge('start', 'a')], { source: 'start', target: 'b' });
    expect(plan.ok && ids(plan.edges)).toEqual(['start->b']);
    expect(plan.ok && plan.replaced.map((e) => e.id)).toEqual(['start->a']);
  });

  it('同じ線を引き直しただけなら、置き換えたことにしない', () => {
    const plan = planConnection(nodes, [edge('start', 'a')], { source: 'start', target: 'a' });
    expect(plan.ok && ids(plan.edges)).toEqual(['start->a']);
    expect(plan.ok && plan.replaced).toEqual([]);
  });

  it('線がある入口へ別のノードから引くと、古い線を置き換える（合流は作らない）', () => {
    const plan = planConnection(nodes, [edge('start', 'a')], { source: 'b', target: 'a' });
    expect(plan.ok && ids(plan.edges)).toEqual(['b->a']);
  });

  it('輪になる線は引けない', () => {
    const plan = planConnection(nodes, [edge('a', 'b')], { source: 'b', target: 'a' });
    expect(plan).toEqual({ ok: false, reason: expect.stringContaining('輪') });
  });

  it('条件分岐は、「はい」「いいえ」の出口ごとに置き換える', () => {
    const taken = [edge('br', 'a', 'true'), edge('br', 'end', 'false')];
    const plan = planConnection(nodes, taken, { source: 'br', target: 'b', sourceHandle: 'true' });
    expect(plan.ok && ids(plan.edges)).toEqual(['br:false->end', 'br:true->b']);
    expect(planConnection(nodes, [], { source: 'br', target: 'a' }).ok).toBe(false);
  });

  it('自分自身・終了から出る線・開始へ入る線は、理由付きで引けない', () => {
    expect(planConnection(nodes, [], { source: 'a', target: 'a' })).toEqual({
      ok: false,
      reason: expect.stringContaining('自分自身'),
    });
    expect(planConnection(nodes, [], { source: 'end', target: 'a' })).toEqual({
      ok: false,
      reason: expect.stringContaining('終了ノードから'),
    });
    expect(planConnection(nodes, [], { source: 'a', target: 'start' })).toEqual({
      ok: false,
      reason: expect.stringContaining('開始ノードへ'),
    });
  });
});

describe('removeNodes', () => {
  const nodes = [node('start', 'start'), node('a', 'llm'), node('end', 'end')];
  const edges = [edge('start', 'a'), edge('a', 'end')];

  it('ノードを消すと、つながっていた線も消える', () => {
    const result = removeNodes(nodes, edges, ['a']);
    expect(result.nodes.map((n) => n.id)).toEqual(['start', 'end']);
    expect(result.edges).toEqual([]);
    expect(result.blocked).toBe(false);
  });

  it('開始ノードは消えず、blocked になる', () => {
    const result = removeNodes(nodes, edges, ['start']);
    expect(result.nodes).toHaveLength(3);
    expect(result.blocked).toBe(true);
  });
});

describe('insertOnEdge / addConnected', () => {
  const nodes = [node('start', 'start'), node('end', 'end')];
  const edges = [edge('start', 'end')];
  const at = { x: 10, y: 20 };

  it('線の途中に生成AI を差し込むと、A → N → B になる', () => {
    const result = insertOnEdge(nodes, edges, 'start->end', 'llm', at);
    expect(result.node.id).toBe('llm');
    expect(result.node.position).toEqual(at);
    expect(result.edges.map((e) => e.id).sort()).toEqual(['llm->end', 'start->llm']);
  });

  it('条件分岐を差し込むと、後ろへは「はい」の出口から出す', () => {
    const result = insertOnEdge(nodes, edges, 'start->end', 'branch', at);
    expect(result.edges.map((e) => e.id).sort()).toEqual(['branch:true->end', 'start->branch']);
  });

  it('終了を差し込むと、終了から線は出せないため、前からの線だけにする', () => {
    const result = insertOnEdge(nodes, edges, 'start->end', 'end', at);
    expect(result.edges.map((e) => e.id)).toEqual(['start->end-2']);
  });

  it('出口から足すと、線のない出口ならつなぎ、線があれば途中に差し込む', () => {
    const free = addConnected(
      [node('start', 'start')],
      [],
      { source: 'start', sourceHandle: null },
      'llm',
      at,
    );
    expect(free.edges.map((e) => e.id)).toEqual(['start->llm']);
    const taken = addConnected(nodes, edges, { source: 'start', sourceHandle: null }, 'llm', at);
    expect(taken.edges.map((e) => e.id).sort()).toEqual(['llm->end', 'start->llm']);
  });
});

describe('nodeIdsInMessage', () => {
  it('「ノード「…」」の ID か名前から、ノードを探す', () => {
    const nodes = [
      node('start', 'start'),
      { ...node('answer', 'llm'), data: { ...node('answer', 'llm').data, label: '回答' } },
    ];
    expect(
      nodeIdsInMessage(nodes, 'ノード「answer」: API_KEY: 環境変数 X が設定されていません'),
    ).toEqual(['answer']);
    expect(nodeIdsInMessage(nodes, 'FAILURE: ノード「回答」: 失敗')).toEqual(['answer']);
    expect(nodeIdsInMessage(nodes, '保存しました')).toEqual([]);
  });
});

describe('applyVendor', () => {
  const group: VendorSpec[] = [
    {
      name: 'Bedrock',
      id: '97',
      label: 'Bedrock',
      fields: [
        {
          name: 'URL',
          label: 'URL',
          default: 'https://bedrock.example',
          placeholder: '',
          secret: false,
        },
        {
          name: 'API_KEY',
          label: 'API キー',
          default: '${BEDROCK_API_KEY}',
          placeholder: '',
          secret: true,
        },
        {
          name: 'MODEL_NAME',
          label: 'モデル名',
          default: 'claude',
          placeholder: '',
          secret: false,
        },
      ],
      fixed: {},
    },
    {
      name: 'Echo',
      id: '99',
      label: 'Echo',
      fields: [],
      fixed: { URL: 'http://echo.invalid', API_KEY: 'echo', MODEL_NAME: 'echo' },
    },
  ];

  it('VENDOR の既定値を入れ、ほかのプロパティは残す', () => {
    const next = applyVendor(
      { VENDOR: 'Echo', URL: 'http://echo.invalid', TEMPERATURE: '0.2' },
      'VENDOR',
      group[0],
      group,
    );
    expect(next).toEqual({
      VENDOR: 'Bedrock',
      URL: 'https://bedrock.example',
      API_KEY: '${BEDROCK_API_KEY}',
      MODEL_NAME: 'claude',
      TEMPERATURE: '0.2',
    });
  });

  it('Echo は欄を出さず、ダミーの値を入れる', () => {
    const next = applyVendor({ VENDOR: 'Bedrock', API_KEY: '${X}' }, 'VENDOR', group[1], group);
    expect(next).toEqual({
      VENDOR: 'Echo',
      URL: 'http://echo.invalid',
      API_KEY: 'echo',
      MODEL_NAME: 'echo',
    });
  });

  it('VENDOR は名前（大文字小文字を問わない）でも ID でも候補に当たる', () => {
    expect(findVendor(group, 'bedrock')?.name).toBe('Bedrock');
    expect(findVendor(group, '97')?.name).toBe('Bedrock');
    expect(findVendor(group, 'VertexAI')).toBeUndefined();
  });

  it('接続先で扱う名前は、VENDOR が候補に当たるときだけ詳細設定から外す', () => {
    const groups = [{ vendorKey: 'VENDOR', vendors: group }];
    expect([...vendorOwnedNames({ VENDOR: '97' }, groups)].sort()).toEqual([
      'API_KEY',
      'MODEL_NAME',
      'URL',
      'VENDOR',
    ]);
    expect(vendorOwnedNames({ VENDOR: 'VertexAI', URL: 'x' }, groups).size).toBe(0);
  });

  it('環境変数の参照だけの値から、名前を取り出す', () => {
    expect(envReferenceName('${BEDROCK_API_KEY}')).toBe('BEDROCK_API_KEY');
    expect(envReferenceName('sk-${X}')).toBeNull();
  });
});

describe('入力元と資料', () => {
  const { nodes, edges } = toFlow(newGraph('wf', 'x', ['svc'], 'rag-check'));

  it('入力元に選べるのは、前にある開始と生成AI だけ', () => {
    expect(
      sourceOptions(nodes, edges, 'end-ok')
        .map((n) => n.id)
        .sort(),
    ).toEqual(['answer', 'judge', 'start']);
    expect(sourceOptions(nodes, edges, 'search').map((n) => n.id)).toEqual(['start']);
  });

  it('直前のノードは、入る線の元', () => {
    expect(previousNode(nodes, edges, 'judge')?.id).toBe('answer');
    expect(previousNode(nodes, edges, 'start')).toBeNull();
  });

  it('前にある検索ノードを返す', () => {
    expect(upstreamRetrievalNodes(nodes, edges, 'answer').map((n) => n.id)).toEqual(['search']);
    expect(upstreamRetrievalNodes(nodes, edges, 'search')).toEqual([]);
  });
});

describe('edgeLabel', () => {
  it('線に、流れるもの（質問・答え・資料・はい／いいえ）を出す', () => {
    const { nodes, edges } = toFlow(newGraph('wf', 'x', ['svc'], 'rag-check'));
    const label = (source: string, handle?: string) =>
      edgeLabel(
        nodes,
        edges,
        edges.find((e) => e.source === source && (e.sourceHandle ?? undefined) === handle) as Edge,
      );

    expect(label('start')).toBe('質問');
    expect(label('search')).toBe('質問＋資料');
    expect(label('judge')).toBe('答え＋資料');
    expect(label('check', 'true')).toBe('はい: 答え＋資料');
  });

  it('検索のない普通のチャットでは、資料を付けない', () => {
    const { nodes, edges } = toFlow(newGraph('wf', 'x', ['svc']));

    expect(edgeLabel(nodes, edges, edges[1])).toBe('答え');
  });
});

describe('promptPreview', () => {
  it('指示と、前から来た文章を空行でつなぐ', () => {
    expect(promptPreview('一言で', '開始の質問', false)).toBe('一言で\n\n（開始の質問）');
  });

  it('指示が空なら、文章だけ', () => {
    expect(promptPreview('  ', '回答の答え', false)).toBe('（回答の答え）');
  });

  it('元の質問も渡すときは、見出しで分ける', () => {
    expect(promptPreview('直して', '回答の答え', true)).toBe(
      '直して\n\n【元の質問】\n（開始ノードの質問）\n\n【前のノードの出力】\n（回答の答え）',
    );
  });
});

describe('runInputReceivers', () => {
  function llm(id: string, config: { includeAttachment?: boolean; includeHistory?: boolean }) {
    const n = node(id, 'llm');
    return { ...n, data: { ...n.data, config: { ...n.data.config, ...config } } };
  }

  it('添付・会話履歴を渡す生成AI があれば、受け取ると返す', () => {
    const nodes = [node('start', 'start'), llm('a', { includeAttachment: true, includeHistory: true })];

    expect(runInputReceivers(nodes, [edge('start', 'a')])).toEqual({
      attachment: true,
      history: true,
    });
  });

  it('チェックがなければ、受け取らないと返す', () => {
    const nodes = [node('start', 'start'), llm('a', {})];

    expect(runInputReceivers(nodes, [edge('start', 'a')])).toEqual({
      attachment: false,
      history: false,
    });
  });

  it('資料を使って答える生成AI は、チェックしていても添付を受け取らない', () => {
    const nodes = [
      node('start', 'start'),
      node('ret', 'retrieval'),
      llm('a', { includeAttachment: true, includeHistory: true }),
    ];

    expect(runInputReceivers(nodes, [edge('start', 'ret'), edge('ret', 'a')])).toEqual({
      attachment: false,
      history: true,
    });
  });
});
