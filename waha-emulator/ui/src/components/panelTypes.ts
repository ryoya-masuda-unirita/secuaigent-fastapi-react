import type { Edge } from '@xyflow/react';
import type { NodeConfig, PropertyCatalog } from '../api/types';
import type { FlowNode } from '../editor/model';

export interface NodePanelProps {
  node: FlowNode;
  nodes: FlowNode[];
  edges: Edge[];
  catalog: PropertyCatalog | null;
  onConfigChange: (id: string, patch: Partial<NodeConfig>) => void;
}
