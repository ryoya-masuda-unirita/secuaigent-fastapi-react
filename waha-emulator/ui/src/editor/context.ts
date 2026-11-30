import { createContext, useContext } from 'react';
import type { Edge } from '@xyflow/react';
import type { WorkflowKind } from '../api/types';

/** 試し実行での、ノードの状態。 */
export type NodeStatus = 'running' | 'success' | 'error';

/** 足すノードのメニューを、どこから開いたか（出口から・線の途中から）。 */
export type AddOrigin =
  { kind: 'exit'; source: string; sourceHandle: string | null } | { kind: 'edge'; edgeId: string };

/** キャンバスの部品（ノード・線）が使う、操作と状態。 */
export interface CanvasActions {
  deleteNode: (id: string) => void;
  deleteEdge: (id: string) => void;
  /** 足すノードのメニューを、画面の座標に開く。 */
  openAddMenu: (origin: AddOrigin, at: { x: number; y: number }) => void;
  statuses: Record<string, NodeStatus>;
  /** エラーで、問題のあるノード。 */
  errorNodeIds: ReadonlySet<string>;
  /** 線がつながっている出口（`ノードID:出口`。出口の名前がなければ空）。＋ は線のない出口にだけ出す。 */
  usedExits: ReadonlySet<string>;
  kind: WorkflowKind;
  edges: readonly Edge[];
}

/** usedExits のキー。 */
export function exitKey(source: string, handle: string | null | undefined): string {
  return `${source}:${handle ?? ''}`;
}

const noop = () => {};

export const CanvasContext = createContext<CanvasActions>({
  deleteNode: noop,
  deleteEdge: noop,
  openAddMenu: noop,
  statuses: {},
  errorNodeIds: new Set(),
  usedExits: new Set(),
  kind: 'chat',
  edges: [],
});

export function useCanvas(): CanvasActions {
  return useContext(CanvasContext);
}

/** パレットからドラッグするときの、データの種類。 */
export const PALETTE_MIME = 'application/x-waha-node';
/** キャンバスの線の種類（曲線・矢印・× ＋）。 */
export const FLOW_EDGE_TYPE = 'flow';
