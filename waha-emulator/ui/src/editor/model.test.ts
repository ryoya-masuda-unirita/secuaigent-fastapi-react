import type { Edge } from '@xyflow/react';
import { describe, expect, it } from 'vitest';

import type { GraphData, LegacyGraphData, NodeType } from '../api/types';
import {
  CONNECTION_PRESETS,
  RAG_CHECK_NG_TEXT,
  addNode,
  canAddNode,
  canConnect,
  convertLegacy,
  edgeLabel,
  fromFlow,
  isDirty,
  newGraph,
  normalize,
  presetOf,
  previousNode,
  promptPreview,
  sourceOptions,
  toFlow,
  upstreamRetrievalNodes,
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
  return { ...addNode([], type), id };
}

describe('toFlow / fromFlow', () => {
  it.each(['chat', 'rag', 'rag-check'] as const)(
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
        { id: 'gen', type: 'generative-ai', position: { x: 2, y: 0 }, properties: { VENDOR: 'Echo' } },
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

describe('canConnect', () => {
  const nodes = [node('start', 'start'), node('a', 'llm'), node('b', 'llm'), node('br', 'branch'), node('end', 'end')];

  it('まだ線のない出口から、線のない入口へは引ける', () => {
    expect(canConnect(nodes, [], { source: 'start', target: 'a' }).ok).toBe(true);
  });

  it('入口に線があると、合流になるため引けない', () => {
    const check = canConnect(nodes, [edge('start', 'a')], { source: 'b', target: 'a' });
    expect(check).toEqual({ ok: false, reason: expect.stringContaining('合流') });
  });

  it('輪になる線は引けない', () => {
    const check = canConnect(nodes, [edge('a', 'b')], { source: 'b', target: 'a' });
    expect(check).toEqual({ ok: false, reason: expect.stringContaining('輪') });
  });

  it('条件分岐は、「はい」「いいえ」の出口から 1 本ずつ引ける', () => {
    expect(canConnect(nodes, [], { source: 'br', target: 'a', sourceHandle: 'true' }).ok).toBe(true);
    expect(canConnect(nodes, [], { source: 'br', target: 'a' }).ok).toBe(false);
    const taken = [edge('br', 'a', 'true')];
    expect(canConnect(nodes, taken, { source: 'br', target: 'b', sourceHandle: 'true' }).ok).toBe(false);
  });

  it('終了から出る線・開始へ入る線は引けない', () => {
    expect(canConnect(nodes, [], { source: 'end', target: 'a' }).ok).toBe(false);
    expect(canConnect(nodes, [], { source: 'a', target: 'start' }).ok).toBe(false);
  });
});

describe('入力元と資料', () => {
  const { nodes, edges } = toFlow(newGraph('wf', 'x', ['svc'], 'rag-check'));

  it('入力元に選べるのは、前にある開始と生成AI だけ', () => {
    expect(sourceOptions(nodes, edges, 'end-ok').map((n) => n.id).sort()).toEqual([
      'answer',
      'judge',
      'start',
    ]);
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
      edgeLabel(nodes, edges, edges.find((e) => e.source === source && (e.sourceHandle ?? undefined) === handle) as Edge);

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

describe('presetOf', () => {
  it('ひな形と同じ接続なら、その ID を返し、違えば null', () => {
    const bedrock = CONNECTION_PRESETS.find((p) => p.id === 'bedrock');
    expect(presetOf({ ...(bedrock?.properties ?? {}) })).toBe('bedrock');
    expect(presetOf({ VENDOR: 'Bedrock' })).toBeNull();
  });
});
