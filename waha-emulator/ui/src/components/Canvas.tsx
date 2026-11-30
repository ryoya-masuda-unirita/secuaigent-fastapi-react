import {
  Background,
  BackgroundVariant,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  useReactFlow,
  type Connection,
  type Edge,
  type FinalConnectionState,
  type OnEdgesChange,
  type OnNodesChange,
} from '@xyflow/react';
import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent } from 'react';

import type { NodeType, Position } from '../api/types';
import {
  CanvasContext,
  FLOW_EDGE_TYPE,
  PALETTE_MIME,
  exitKey,
  type AddOrigin,
  type NodeStatus,
} from '../editor/context';
import {
  FLOW_NODE_TYPE,
  NODE_LABELS,
  NODE_SUMMARIES,
  PALETTE_TYPES,
  START_UNDELETABLE_REASON,
  edgeLabel,
  workflowKind,
  type FlowNode,
} from '../editor/model';
import type { Rejection } from '../editor/useEditor';
import { portId } from '../editor/ports';
import { FloatingMenu, MenuItem } from './FloatingMenu';
import { AlertIcon, LockIcon, TrashIcon } from './icons';
import { NODE_STYLES } from './nodeStyle';
import { WorkflowEdge, type FlowEdge } from './WorkflowEdge';
import { WorkflowNode } from './WorkflowNode';

const NODE_TYPES = { [FLOW_NODE_TYPE]: WorkflowNode };
const EDGE_TYPES = { [FLOW_EDGE_TYPE]: WorkflowEdge };
const DELETE_KEYS = ['Delete', 'Backspace'];
/** 引けない理由を出しておく時間。 */
const HINT_MS = 3500;
/** 足したノードを、カーソルの位置から、カードの左上がずれる量（カーソルがカードの左端の中ほどに来る）。 */
const DROP_OFFSET = { x: 16, y: 40 };
/** 線の途中に差し込んだノードを、線から下にずらす量（画面の px）。 */
const INSERT_OFFSET_Y = 90;
const MINIMAP_COLOR = (node: FlowNode) => NODE_STYLES[node.data.nodeType]?.color ?? '#94a3b8';

/**
 * 足すノードのメニューに出す種類。線の途中（線のある出口を含む）には、終了を出さない
 * （終了から線は出せないため、差し込むと後ろのノードが切り離される）。
 */
function addableTypes(origin: AddOrigin | null, usedExits: ReadonlySet<string>): NodeType[] {
  const intoLine =
    origin?.kind === 'edge' ||
    (origin?.kind === 'exit' && usedExits.has(exitKey(origin.source, origin.sourceHandle)));
  return PALETTE_TYPES.filter((type) => !(intoLine && type === 'end'));
}

type Menu =
  | { kind: 'add'; origin: AddOrigin | null; x: number; y: number }
  | { kind: 'node'; nodeId: string; x: number; y: number }
  | { kind: 'edge'; edgeId: string; x: number; y: number };

interface Hint {
  id: number;
  x: number;
  y: number;
  text: string;
}

interface Props {
  graphId: string;
  nodes: FlowNode[];
  edges: Edge[];
  colorMode: 'light' | 'dark';
  /** ミニマップを出すか（下のパネルでキャンバスが低いときは、ノードに重なるため隠す）。 */
  showMinimap: boolean;
  statuses: Record<string, NodeStatus>;
  errorNodeIds: ReadonlySet<string>;
  onNodesChange: OnNodesChange<FlowNode>;
  onEdgesChange: OnEdgesChange;
  onConnect: (connection: Connection) => Rejection | null;
  onDeleteNode: (id: string) => void;
  onDeleteEdge: (id: string) => void;
  onAddNode: (type: NodeType, position: Position) => void;
  onAddAfter: (
    from: { source: string; sourceHandle: string | null },
    type: NodeType,
    position: Position,
  ) => void;
  onInsertNode: (edgeId: string, type: NodeType, position: Position) => void;
}

export function Canvas({
  graphId,
  nodes,
  edges,
  colorMode,
  showMinimap,
  statuses,
  errorNodeIds,
  onNodesChange,
  onEdgesChange,
  onConnect,
  onDeleteNode,
  onDeleteEdge,
  onAddNode,
  onAddAfter,
  onInsertNode,
}: Props) {
  const flow = useReactFlow<FlowNode, FlowEdge>();
  const [menu, setMenu] = useState<Menu | null>(null);
  const [hint, setHint] = useState<Hint | null>(null);
  // 最後にポインターがあった場所（線を離した場所に、引けない理由を出すため）
  const pointer = useRef({ x: 0, y: 0 });
  const rejected = useRef<string | null>(null);
  const connectedNow = useRef(false);

  useEffect(() => {
    if (!hint) return;
    const timer = window.setTimeout(() => setHint(null), HINT_MS);
    return () => window.clearTimeout(timer);
  }, [hint]);

  // 線に、何が流れるか（質問・答え・資料など）を出す。保存する定義には含めない
  const flowEdges = useMemo<FlowEdge[]>(
    () =>
      edges.map((edge) => ({
        ...edge,
        type: FLOW_EDGE_TYPE,
        data: {
          label: portId(edge.sourceHandle) !== null
            ? edgeLabel(nodes, edges, edge)
            : edge.sourceHandle === 'true' ? '実行: はい' : edge.sourceHandle === 'false' ? '実行: いいえ' : '実行',
          isData: portId(edge.sourceHandle) !== null,
        },
        markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16 },
      })),
    [nodes, edges],
  );

  const closeMenu = useCallback(() => setMenu(null), []);
  const openAddMenu = useCallback((origin: AddOrigin | null, at: { x: number; y: number }) => {
    setMenu({ kind: 'add', origin, x: at.x, y: at.y });
  }, []);

  const showHint = useCallback((text: string) => {
    setHint({ id: Date.now(), x: pointer.current.x, y: pointer.current.y, text });
  }, []);

  const connect = useCallback(
    (connection: Connection) => {
      connectedNow.current = true;
      const rejection = onConnect(connection);
      rejected.current = rejection?.reason ?? null;
    },
    [onConnect],
  );

  // 線を離したとき: 引けなかったら理由を、空いている所で離したら、足すノードのメニューを出す
  const connectEnd = useCallback(
    (event: MouseEvent | TouchEvent, state: FinalConnectionState) => {
      const point = 'changedTouches' in event ? event.changedTouches[0] : event;
      pointer.current = { x: point.clientX, y: point.clientY };
      if (rejected.current) {
        showHint(rejected.current);
      } else if (!connectedNow.current && !state.toNode && state.fromNode && state.fromHandle) {
        if (state.fromHandle.type === 'source' && portId(state.fromHandle.id) === null) {
          openAddMenu(
            {
              kind: 'exit',
              source: state.fromNode.id,
              sourceHandle: state.fromHandle.id ?? null,
            },
            pointer.current,
          );
        }
      } else if (!connectedNow.current && state.toNode && state.toNode.id === state.fromNode?.id) {
        showHint('自分自身には線を引けません');
      }
      rejected.current = null;
      connectedNow.current = false;
    },
    [openAddMenu, showHint],
  );

  const positionAt = useCallback(
    (x: number, y: number): Position => {
      const point = flow.screenToFlowPosition({ x, y });
      return { x: point.x - DROP_OFFSET.x, y: point.y - DROP_OFFSET.y };
    },
    [flow],
  );

  const pickType = (type: NodeType) => {
    if (!menu || menu.kind !== 'add') return;
    // 線の途中に差し込むときは、元の線に重ならないよう、少し下に置く
    const below = menu.origin?.kind === 'edge' ? INSERT_OFFSET_Y : 0;
    const position = positionAt(menu.x + 40, menu.y + below);
    if (menu.origin?.kind === 'exit') {
      onAddAfter(
        { source: menu.origin.source, sourceHandle: menu.origin.sourceHandle },
        type,
        position,
      );
    } else if (menu.origin?.kind === 'edge') {
      onInsertNode(menu.origin.edgeId, type, position);
    } else {
      onAddNode(type, position);
    }
    setMenu(null);
  };

  const onDragOver = (event: DragEvent) => {
    if (!event.dataTransfer.types.includes(PALETTE_MIME)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'copy';
  };
  const onDrop = (event: DragEvent) => {
    const type = event.dataTransfer.getData(PALETTE_MIME) as NodeType;
    if (!PALETTE_TYPES.includes(type)) return;
    event.preventDefault();
    onAddNode(type, positionAt(event.clientX, event.clientY));
  };

  const usedExits = useMemo(
    () => new Set(edges.map((edge) => exitKey(edge.source, edge.sourceHandle))),
    [edges],
  );
  const actions = useMemo(
    () => ({
      deleteNode: onDeleteNode,
      deleteEdge: onDeleteEdge,
      openAddMenu,
      statuses,
      errorNodeIds,
      usedExits,
      kind: workflowKind(nodes),
      edges,
    }),
    [onDeleteNode, onDeleteEdge, openAddMenu, statuses, errorNodeIds, usedExits, nodes, edges],
  );

  const menuNode = menu?.kind === 'node' ? nodes.find((n) => n.id === menu.nodeId) : undefined;

  return (
    <CanvasContext.Provider value={actions}>
      <div
        className="relative h-full w-full bg-canvas"
        onPointerMove={(event) => {
          pointer.current = { x: event.clientX, y: event.clientY };
        }}
        onDragOver={onDragOver}
        onDrop={onDrop}
        data-testid="canvas"
      >
        <ReactFlow<FlowNode, FlowEdge>
          key={graphId}
          nodes={nodes}
          edges={flowEdges}
          nodeTypes={NODE_TYPES}
          edgeTypes={EDGE_TYPES}
          forceColorMode={colorMode}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange as OnEdgesChange<FlowEdge>}
          onConnect={connect}
          onConnectEnd={connectEnd}
          onNodeContextMenu={(event, node) => {
            event.preventDefault();
            setMenu({ kind: 'node', nodeId: node.id, x: event.clientX, y: event.clientY });
          }}
          onEdgeContextMenu={(event, edge) => {
            event.preventDefault();
            setMenu({ kind: 'edge', edgeId: edge.id, x: event.clientX, y: event.clientY });
          }}
          onPaneContextMenu={(event) => {
            event.preventDefault();
            openAddMenu(null, { x: event.clientX, y: event.clientY });
          }}
          deleteKeyCode={DELETE_KEYS}
          connectionRadius={36}
          defaultEdgeOptions={{ type: FLOW_EDGE_TYPE }}
          proOptions={{ hideAttribution: true }}
          fitView
          fitViewOptions={{ maxZoom: 1, padding: 0.25 }}
        >
          <Background variant={BackgroundVariant.Dots} gap={22} size={1.4} className="wf-dots" />
          <Controls position="bottom-right" showInteractive={false} className="wf-controls" />
          {showMinimap && (
            <MiniMap
              position="bottom-right"
              pannable
              zoomable
              nodeColor={MINIMAP_COLOR}
              nodeBorderRadius={8}
              className="wf-minimap"
            />
          )}
        </ReactFlow>

        {hint && (
          <div
            key={hint.id}
            role="alert"
            className="wf-pop pointer-events-none fixed z-50 flex max-w-xs items-start gap-2 rounded-xl border border-red-200 bg-surface px-3 py-2 text-sm text-red-600 shadow-lg dark:border-red-500/40 dark:text-red-300"
            style={{ left: hint.x + 14, top: hint.y + 14 }}
          >
            <AlertIcon size={16} className="mt-0.5 shrink-0" />
            <span>{hint.text}</span>
          </div>
        )}
      </div>

      {menu?.kind === 'add' && (
        <FloatingMenu x={menu.x} y={menu.y} label="足すノード" onClose={closeMenu}>
          <div className="px-2.5 pt-1.5 pb-1 text-xs font-medium text-muted">
            {menu.origin?.kind === 'edge'
              ? '線の途中に足す'
              : menu.origin
                ? '後ろにつないで足す'
                : 'ここに足す'}
          </div>
          {addableTypes(menu.origin, usedExits).map((type) => {
            const { Icon, color } = NODE_STYLES[type];
            return (
              <MenuItem
                key={type}
                onSelect={() => pickType(type)}
                icon={
                  <span style={{ color }}>
                    <Icon size={16} />
                  </span>
                }
                hint={NODE_SUMMARIES[type]}
              >
                {NODE_LABELS[type]}
              </MenuItem>
            );
          })}
        </FloatingMenu>
      )}
      {menu?.kind === 'node' && menuNode && (
        <FloatingMenu x={menu.x} y={menu.y} label="ノードの操作" onClose={closeMenu}>
          {menuNode.data.nodeType === 'start' ? (
            <MenuItem
              onSelect={closeMenu}
              icon={<LockIcon size={16} />}
              hint={START_UNDELETABLE_REASON}
              disabled
            >
              削除できません
            </MenuItem>
          ) : (
            <MenuItem
              danger
              onSelect={() => {
                onDeleteNode(menuNode.id);
                closeMenu();
              }}
              icon={<TrashIcon size={16} />}
              hint="つながっている線も消えます"
            >
              ノード「{menuNode.data.label}」を削除
            </MenuItem>
          )}
        </FloatingMenu>
      )}
      {menu?.kind === 'edge' && (
        <FloatingMenu x={menu.x} y={menu.y} label="線の操作" onClose={closeMenu}>
          <MenuItem
            danger
            onSelect={() => {
              onDeleteEdge(menu.edgeId);
              closeMenu();
            }}
            icon={<TrashIcon size={16} />}
          >
            線を削除
          </MenuItem>
        </FloatingMenu>
      )}
    </CanvasContext.Provider>
  );
}
