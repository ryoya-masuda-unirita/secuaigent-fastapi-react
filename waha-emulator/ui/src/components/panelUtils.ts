import type { Edge } from '@xyflow/react';
import { previousNode, type FlowNode } from '../editor/model';

export const FROM_LINE = '';
export const FIXED_TEXT = '__fixed__';
export const NOTHING_HIDDEN: ReadonlySet<string> = new Set();

/** ノードの入力の呼び名（プレビューに使う）。 */
export function inputName(node: FlowNode, nodes: FlowNode[], edges: Edge[]): string {
  const source = node.data.config.source;
  const chosen = source ? nodes.find((n) => n.id === source) : previousNode(nodes, edges, node.id);
  if (!chosen) return '前のノードの出力';
  if (chosen.data.nodeType === 'start') return `${chosen.data.label}の質問`;
  if (chosen.data.nodeType === 'llm') return `${chosen.data.label}の答え`;
  return `${chosen.data.label}から来た文章`;
}
