import type { Node } from '@xyflow/react';
import type { NodeConfig, NodeType } from '../api/types';

/** キャンバスのノードが持つデータ。 */
export interface FlowNodeData extends Record<string, unknown> {
  nodeType: NodeType;
  label: string;
  config: NodeConfig;
}

export type FlowNode = Node<FlowNodeData, 'workflow'>;

export const FLOW_NODE_TYPE = 'workflow';
