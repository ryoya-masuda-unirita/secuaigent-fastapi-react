import ports from './ports.generated.json';
import type { NodeType, WorkflowKind } from '../api/types';

export type PortType = 'text' | 'file' | 'history' | 'textData' | 'documents' | 'parameters' | 'result';
export interface Port {
  id: string;
  label: string;
  type: PortType;
  description: string;
}

/** 実行線と区別するため、画面のデータハンドルには接頭辞を付ける。 */
export const DATA_HANDLE_PREFIX = 'data:';
export const dataHandle = (id: string): string => `${DATA_HANDLE_PREFIX}${id}`;
export const portId = (handle: string | null | undefined): string | null =>
  handle?.startsWith(DATA_HANDLE_PREFIX) ? handle.slice(DATA_HANDLE_PREFIX.length) : null;

export function outputPorts(type: NodeType, kind: WorkflowKind): readonly Port[] {
  return (ports[type].outputs as Port[]).filter((port) => type !== 'start' || (['file', 'parameters'].includes(port.id) === (kind !== 'chat')));
}

export function inputPorts(type: NodeType, kind: WorkflowKind): readonly Port[] {
  if (type !== 'end') return ports[type].inputs as Port[];
  return (ports.end.inputs as Port[]).filter((port) => port.id === (kind === 'chat' ? 'text' : 'result'));
}

export function compatiblePorts(source: Port, target: Port): boolean {
  return source.type === target.type;
}
