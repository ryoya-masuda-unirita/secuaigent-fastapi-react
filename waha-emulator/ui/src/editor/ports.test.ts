import { describe, expect, it } from 'vitest';
import { compatiblePorts, dataHandle, inputPorts, outputPorts, portId } from './ports';

describe('ノードの入出力', () => {
  it('チャット開始と学習開始の値をそれぞれ表示する', () => {
    expect(outputPorts('start', 'chat').map((p) => p.id)).toEqual(['question', 'attachment', 'history', 'textData']);
    expect(outputPorts('start', 'learn').map((p) => p.id)).toEqual(['file', 'parameters']);
    expect(inputPorts('end', 'chat').map((p) => p.id)).toEqual(['text']);
    expect(inputPorts('end', 'sync').map((p) => p.id)).toEqual(['result']);
  });
  it('同じ種類だけを接続し、実行ハンドルとデータを区別する', () => {
    const question = outputPorts('start', 'chat')[0];
    const llm = inputPorts('llm', 'chat');
    expect(compatiblePorts(question, llm.find((p) => p.id === 'text')!)).toBe(true);
    expect(compatiblePorts(question, llm.find((p) => p.id === 'attachment')!)).toBe(false);
    expect(portId(dataHandle('question'))).toBe('question');
    expect(portId('true')).toBeNull();
  });
});
