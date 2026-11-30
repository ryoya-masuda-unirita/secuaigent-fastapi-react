import { describe, expect, it } from 'vitest';
import { cleanPortConfig, edgeFromGraph, edgeToGraph } from './portGraph';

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
});
