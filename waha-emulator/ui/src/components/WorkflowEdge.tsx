import {
  BaseEdge,
  EdgeLabelRenderer,
  getBezierPath,
  type Edge,
  type EdgeProps,
} from '@xyflow/react';
import { useEffect, useRef, useState, type MouseEvent } from 'react';

import { FLOW_EDGE_TYPE, useCanvas } from '../editor/context';
import { CloseIcon, PlusIcon } from './icons';

/** 線のデータ（何が流れるか）。保存する定義には含めない。 */
export type FlowEdge = Edge<{ label: string; isData?: boolean }, typeof FLOW_EDGE_TYPE>;

/** ホバーを外れてから、ボタンを隠すまでの時間（線からボタンへ指を動かす間に消えないように）。 */
const HIDE_DELAY_MS = 250;
/** ラベルとボタンの重なり順（選んだ線は React Flow が 1000 まで上げるため、それより上）。 */
const LABEL_Z_INDEX = 1001;
/** 線の当たり判定の太さ（細い線でも、つかみやすくする）。 */
const HIT_WIDTH = 24;

/** なめらかな曲線。流れる向きを矢印と動く点線で示し、ホバーで × と ＋ を出す。 */
export function WorkflowEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  selected,
  markerEnd,
  data,
}: EdgeProps<FlowEdge>) {
  const { deleteEdge, openAddMenu } = useCanvas();
  const [hovered, setHovered] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  const [path, labelX, labelY] = getBezierPath({
    sourceX,
    sourceY,
    targetX,
    targetY,
    sourcePosition,
    targetPosition,
  });

  useEffect(() => () => window.clearTimeout(timer.current), []);

  const enter = () => {
    window.clearTimeout(timer.current);
    setHovered(true);
  };
  const leave = () => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setHovered(false), HIDE_DELAY_MS);
  };
  const active = hovered || selected;
  const label = data?.label ?? '';

  const insert = (event: MouseEvent) => {
    event.stopPropagation();
    openAddMenu({ kind: 'edge', edgeId: id }, { x: event.clientX, y: event.clientY });
  };

  return (
    <>
      <BaseEdge
        id={id}
        path={path}
        markerEnd={markerEnd}
        className={active ? 'wf-edge wf-edge-active' : 'wf-edge'}
        interactionWidth={0}
      />
      <path d={path} className="wf-edge-flow" fill="none" />
      <path
        d={path}
        fill="none"
        stroke="transparent"
        strokeWidth={HIT_WIDTH}
        className="react-flow__edge-interaction"
        onMouseEnter={enter}
        onMouseLeave={leave}
        data-testid={`edge-hit-${id}`}
      />
      <EdgeLabelRenderer>
        <div
          className="nodrag nopan pointer-events-auto absolute flex items-center gap-1"
          style={{
            transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
            // ホバー中だけ、線の当たり判定（太い透明の線）やノードより手前に出し、× ＋ を押せるようにする
            // （いつも手前に出すと、近くのノードを覆ってしまう）
            zIndex: active ? LABEL_Z_INDEX : undefined,
          }}
          onMouseEnter={enter}
          onMouseLeave={leave}
          data-testid={`edge-label-${id}`}
        >
          {label && (
            <span
              className={`rounded-full border px-2 py-0.5 text-[11px] font-medium shadow-sm transition-colors ${
                active
                  ? 'border-primary/40 bg-primary-soft text-primary'
                  : 'border-line bg-surface text-muted'
              }`}
            >
              {label}
            </span>
          )}
          {active && (
            <>
              {!data?.isData && <button
                type="button"
                onClick={insert}
                aria-label="線の途中にノードを足す"
                title="線の途中にノードを足す"
                className="flex h-6 w-6 items-center justify-center rounded-full border border-line-strong bg-surface text-muted shadow-sm hover:border-primary hover:text-primary"
              >
                <PlusIcon size={12} />
              </button>}
              <button
                type="button"
                onClick={(event) => {
                  event.stopPropagation();
                  deleteEdge(id);
                }}
                aria-label="線を削除"
                title="線を削除"
                className="flex h-6 w-6 items-center justify-center rounded-full border border-line-strong bg-surface text-muted shadow-sm hover:border-red-400 hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-500/15"
              >
                <CloseIcon size={12} />
              </button>
            </>
          )}
        </div>
      </EdgeLabelRenderer>
    </>
  );
}
