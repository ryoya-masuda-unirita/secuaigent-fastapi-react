import { describe, expect, it } from 'vitest';
import { cleanPortConfig, edgeFromGraph, edgeToGraph, planPortConnection, reconcilePortEdges } from './portGraph';
import type { FlowNode } from './flowTypes';
import { fromFlow, isDirty, toFlow } from './model';
import type { GraphData } from '../api/types';

describe('版4 の入出力線', () => {
  it('同じ出力から異なる入口への線を区別し、保存形式に戻す', () => {
    const text = { kind: 'data' as const, source: 'start', sourceHandle: 'question', target: 'llm', targetHandle: 'text' };
    const question = { ...text, targetHandle: 'question' };
    expect(edgeFromGraph(text).id).not.toBe(edgeFromGraph(question).id);
    expect(edgeToGraph(edgeFromGraph(text))).toEqual(text);
    expect(edgeToGraph(edgeFromGraph(question))).toEqual(question);
  });
  it('条件分岐の実行線と旧チェックのない設定を保存する', () => {
    const control = { kind: 'control' as const, source: 'branch', sourceHandle: 'true', target: 'end' };
    expect(edgeToGraph(edgeFromGraph(control))).toEqual(control);
    expect(cleanPortConfig('llm', { instruction: '指示', includeHistory: true, source: 'start' })).toEqual({ instruction: '指示', properties: {} });
  });
  it('片方しか指定されていないデータ線は保存しない', () => {
    expect(() => edgeToGraph({ id: 'bad', source: 'a', target: 'b', sourceHandle: 'data:question' })).toThrow();
  });
  it('実行順序と型を確認し、同じ出力を異なる入口に分岐できる', () => {
    const nodes: FlowNode[] = [
      { id: 'start', type: 'workflow', position: { x: 0, y: 0 }, data: { nodeType: 'start', label: '開始', config: {} } },
      { id: 'llm', type: 'workflow', position: { x: 1, y: 0 }, data: { nodeType: 'llm', label: '生成AI', config: {} } },
    ];
    const controls = [edgeFromGraph({ kind: 'control', source: 'start', target: 'llm' })];
    const first = planPortConnection(nodes, controls, { source: 'start', target: 'llm', sourceHandle: 'data:question', targetHandle: 'data:text' });
    expect(first.ok).toBe(true);
    if (!first.ok) return;
    const second = planPortConnection(nodes, first.edges, { source: 'start', target: 'llm', sourceHandle: 'data:question', targetHandle: 'data:question' });
    expect(second.ok && second.edges).toHaveLength(3);
    expect(planPortConnection(nodes, controls, { source: 'start', target: 'llm', sourceHandle: 'data:question', targetHandle: 'data:attachment' }).ok).toBe(false);
    expect(planPortConnection(nodes, [], { source: 'start', target: 'llm', sourceHandle: 'data:question', targetHandle: 'data:text' }).ok).toBe(false);
    const disconnected = reconcilePortEdges(nodes, first.edges.filter((edge) => edge.sourceHandle?.startsWith('data:')));
    expect(disconnected.edges).toHaveLength(0);
    expect(disconnected.removed).toHaveLength(1);
  });
  it('元の質問の入口には開始ノードの質問だけを受け付ける', () => {
    const nodes: FlowNode[] = [
      { id: 'start', type: 'workflow', position: { x: 0, y: 0 }, data: { nodeType: 'start', label: '開始', config: {} } },
      { id: 'first', type: 'workflow', position: { x: 1, y: 0 }, data: { nodeType: 'llm', label: '生成AI1', config: {} } },
      { id: 'second', type: 'workflow', position: { x: 2, y: 0 }, data: { nodeType: 'llm', label: '生成AI2', config: {} } },
    ];
    const edges = [
      edgeFromGraph({ kind: 'control', source: 'start', target: 'first' }),
      edgeFromGraph({ kind: 'control', source: 'first', target: 'second' }),
    ];
    const wrong = planPortConnection(nodes, edges, { source: 'first', sourceHandle: 'data:answer', target: 'second', targetHandle: 'data:question' });
    expect(wrong).toEqual({ ok: false, reason: '元の質問には、開始ノードの質問をつないでください' });
    expect(planPortConnection(nodes, edges, { source: 'start', sourceHandle: 'data:question', target: 'second', targetHandle: 'data:question' }).ok).toBe(true);
    expect(planPortConnection(nodes, edges, { source: 'first', sourceHandle: 'data:answer', target: 'second', targetHandle: 'data:text' }).ok).toBe(true);
  });
  it('版4の入出力線を読み書きし、順番だけの変更を未保存としない', () => {
    const graph: GraphData = {
      version: 4, id: 'x', name: '例', serviceIds: ['x'],
      nodes: [
        { id: 'start', type: 'start', position: { x: 0, y: 0 } },
        { id: 'end', type: 'end', position: { x: 10, y: 0 } },
      ],
      edges: [
        { kind: 'control', source: 'start', target: 'end' },
        { kind: 'data', source: 'start', sourceHandle: 'question', target: 'end', targetHandle: 'text' },
      ],
    };
    const flow = toFlow(graph);
    const saved = fromFlow(graph, flow.nodes, flow.edges);
    expect(saved.edges).toEqual(graph.edges);
    expect(saved.version).toBe(4);
    expect(isDirty(saved, { ...saved, edges: [...saved.edges].reverse() })).toBe(false);
  });
});
