import type { Edge } from '@xyflow/react';
import type { GraphEdgeData, NodeConfig, NodeType } from '../api/types';
import { DEFAULT_SPLIT_LENGTH } from './nodeDefaults';
import { dataHandle, portId } from './ports';

/** 版 4 の線を React Flow のハンドルに変換する。 */
export function edgeFromGraph(edge: GraphEdgeData): Edge {
  const data = edge.kind === 'data';
  const sourceHandle = data ? dataHandle(edge.sourceHandle ?? '') : (edge.sourceHandle ?? null);
  const targetHandle = data ? dataHandle(edge.targetHandle ?? '') : null;
  return {
    id: JSON.stringify([edge.kind ?? 'control', edge.source, sourceHandle, edge.target, targetHandle]),
    source: edge.source,
    target: edge.target,
    sourceHandle,
    targetHandle,
  };
}

/** 入出力を含む線を版 4 の保存形式にする。 */
export function edgeToGraph(edge: Edge): GraphEdgeData {
  const output = portId(edge.sourceHandle);
  const input = portId(edge.targetHandle);
  if ((output === null) !== (input === null) || output === '' || input === '') {
    throw new Error('データ線の両端には入出力を指定してください');
  }
  if (output !== null && input !== null) {
    return { kind: 'data', source: edge.source, sourceHandle: output, target: edge.target, targetHandle: input };
  }
  return {
    kind: 'control',
    source: edge.source,
    target: edge.target,
    ...(edge.sourceHandle === 'true' || edge.sourceHandle === 'false' ? { sourceHandle: edge.sourceHandle } : {}),
  };
}

/** 入力は線で表し、旧版のチェックや参照設定を保存しない。 */
export function cleanPortConfig(type: NodeType, config: NodeConfig): NodeConfig {
  switch (type) {
    case 'llm': return { instruction: config.instruction ?? '', properties: { ...(config.properties ?? {}) } };
    case 'retrieval': return { properties: { ...(config.properties ?? {}) } };
    case 'branch': {
      const operator = config.operator ?? 'contains';
      return { operator, ...(operator === 'empty' ? {} : { value: config.value ?? '' }) };
    }
    case 'embedding': {
      const operation = config.operation ?? 'learn';
      return operation === 'learn'
        ? { operation, registerMode: config.registerMode ?? 'new', defaultSplitLength: config.defaultSplitLength ?? DEFAULT_SPLIT_LENGTH, properties: { ...(config.properties ?? {}) } }
        : { operation, properties: { ...(config.properties ?? {}) } };
    }
    case 'end': return config.fixedText == null ? {} : { fixedText: config.fixedText };
    default: return {};
  }
}
