import { render } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { NodeProps } from '@xyflow/react';
import { CanvasContext, type CanvasActions } from '../editor/context';
import type { FlowNode } from '../editor/model';

const { updateNodeInternals } = vi.hoisted(() => ({ updateNodeInternals: vi.fn() }));
vi.mock('@xyflow/react', () => ({
  Handle: () => <span />,
  Position: { Left: 'left', Right: 'right' },
  useUpdateNodeInternals: () => updateNodeInternals,
}));

import { WorkflowNode } from './WorkflowNode';

const noop = () => {};
const context: CanvasActions = {
  deleteNode: noop, deleteEdge: noop, openAddMenu: noop,
  statuses: {}, errorNodeIds: new Set(), usedExits: new Set(), kind: 'chat', edges: [],
};
const node = {
  id: 'start', selected: false, data: { nodeType: 'start', label: '開始', config: {} },
} as NodeProps<FlowNode>;

describe('動的な入出力', () => {
  it('チャットと学習を切り替えたらハンドルの位置を再計測する', () => {
    updateNodeInternals.mockClear();
    const { rerender } = render(<CanvasContext.Provider value={context}><WorkflowNode {...node} /></CanvasContext.Provider>);
    expect(updateNodeInternals).toHaveBeenCalledWith('start');
    updateNodeInternals.mockClear();
    rerender(<CanvasContext.Provider value={{ ...context, kind: 'learn' }}><WorkflowNode {...node} /></CanvasContext.Provider>);
    expect(updateNodeInternals).toHaveBeenCalledWith('start');
  });
});
