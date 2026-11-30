import { Handle, Position, useUpdateNodeInternals, type NodeProps } from '@xyflow/react';
import { useEffect, type MouseEvent } from 'react';

import type { NodeConfig, NodeType } from '../api/types';
import { exitKey, useCanvas, type NodeStatus } from '../editor/context';
import {
  HANDLE_LABELS,
  NODE_DESCRIPTIONS,
  NODE_LABELS,
  NODE_SUMMARIES,
  OPERATOR_LABELS,
  OPERATION_NAMES,
  START_UNDELETABLE_REASON,
  type FlowNode,
} from '../editor/model';
import { AlertIcon, CheckIcon, CloseIcon, LockIcon, PlusIcon, SpinnerIcon } from './icons';
import { NODE_STYLES, tint } from './nodeStyle';
import { dataHandle, inputPorts, outputPorts, portId } from '../editor/ports';

const STATUS_LABELS: Record<NodeStatus, string> = {
  running: '実行中',
  success: '成功',
  error: '失敗',
};

/** カードの下に出す、設定のひとこと（何に設定されているかを、開かずに分かるようにする）。 */
function detailOf(type: NodeType, config: NodeConfig): string | null {
  switch (type) {
    case 'llm': {
      const vendor = config.properties?.VENDOR;
      const model = config.properties?.MODEL_NAME;
      if (!vendor) return '接続先が未設定';
      return vendor === 'Echo' ? 'Echo（確認用）' : [vendor, model].filter(Boolean).join(' · ');
    }
    case 'retrieval':
      return config.properties?.VDB_VENDOR ?? 'ベクトル DB が未設定';
    case 'branch': {
      const operator = config.operator ?? 'contains';
      return operator === 'empty'
        ? '文章が空か'
        : `「${config.value ?? ''}」を${OPERATOR_LABELS[operator]}か`;
    }
    case 'embedding': {
      const operation = OPERATION_NAMES[config.operation ?? 'learn'];
      const table = config.properties?.VDB_TABLE_NAME;
      return table ? `${operation} · ${table}` : operation;
    }
    case 'end':
      return config.fixedText != null ? '決まった文で答える' : null;
    default:
      return null;
  }
}

function StatusBadge({ status }: { status: NodeStatus }) {
  const style = {
    running: 'bg-sky-500/15 text-sky-600 dark:text-sky-300',
    success: 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-300',
    error: 'bg-red-500/15 text-red-600 dark:text-red-300',
  }[status];
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${style}`}
    >
      {status === 'running' && <SpinnerIcon size={11} className="animate-spin" />}
      {status === 'success' && <CheckIcon size={11} />}
      {status === 'error' && <AlertIcon size={11} />}
      {STATUS_LABELS[status]}
    </span>
  );
}

/** 出口の点と、その横の「＋」（押すと、つないだ次のノードを足せる）。 */
function Exit({
  nodeId,
  handle,
  top,
  label,
}: {
  nodeId: string;
  handle: string | null;
  top: string;
  label?: string;
}) {
  const { openAddMenu, usedExits } = useCanvas();
  // 線がある出口は、線の途中の ＋ から足す（出口の ＋ が線と重ならないように）
  const free = !usedExits.has(exitKey(nodeId, handle));
  const open = (event: MouseEvent) => {
    event.stopPropagation();
    openAddMenu(
      { kind: 'exit', source: nodeId, sourceHandle: handle },
      { x: event.clientX, y: event.clientY },
    );
  };
  return (
    <>
      <Handle
        id={handle ?? undefined}
        type="source"
        position={Position.Right}
        style={{ top }}
        className="wf-handle"
        aria-label={label ? `出口「${label}」` : '出口'}
      />
      {label && (
        <span
          className="pointer-events-none absolute right-3 -translate-y-1/2 text-[11px] font-medium text-muted"
          style={{ top }}
        >
          {label}
        </span>
      )}
      {free && (
        <button
          type="button"
          onClick={open}
          aria-label={label ? `「${label}」の後ろにノードを足す` : '後ろにノードを足す'}
          title="後ろにノードを足す"
          className="nodrag nopan absolute -right-9 flex h-5 w-5 -translate-y-1/2 items-center justify-center rounded-full border border-line-strong bg-surface text-muted opacity-0 shadow-sm transition group-hover:opacity-100 hover:border-primary hover:text-primary focus-visible:opacity-100"
          style={{ top }}
        >
          <PlusIcon size={12} />
        </button>
      )}
    </>
  );
}

export function WorkflowNode({ id, data, selected }: NodeProps<FlowNode>) {
  const { deleteNode, statuses, errorNodeIds, kind, edges } = useCanvas();
  const updateNodeInternals = useUpdateNodeInternals();
  // ワークフローの種類でハンドルの ID と数が変わるため、接続位置を再計測する。
  useEffect(() => updateNodeInternals(id), [id, kind, data.nodeType, updateNodeInternals]);
  const { Icon, color } = NODE_STYLES[data.nodeType];
  const status = statuses[id];
  const isError = status === 'error' || errorNodeIds.has(id);
  const isStart = data.nodeType === 'start';
  const detail = detailOf(data.nodeType, data.config);

  const frame = isError
    ? 'border-red-500 wf-node-error'
    : status === 'running'
      ? 'border-sky-400 wf-node-running'
      : status === 'success'
        ? 'border-emerald-500'
        : selected
          ? 'border-primary'
          : 'border-line hover:border-line-strong';

  return (
    <div
      className={`group relative w-56 rounded-2xl border-2 bg-surface shadow-[0_1px_3px_rgba(0,0,0,0.06),0_4px_16px_rgba(0,0,0,0.04)] transition-colors ${frame} ${selected ? 'ring-4 ring-primary/15' : ''}`}
      data-testid={`node-${data.nodeType}`}
      data-node-id={id}
      data-status={status ?? (isError ? 'error' : undefined)}
      title={NODE_DESCRIPTIONS[data.nodeType]}
    >
      {!isStart && (
        <Handle type="target" position={Position.Left} style={{ top: 28 }} className="wf-handle" aria-label="実行の入口" />
      )}
      <div className="flex items-start gap-3 px-4 pr-16 pt-3.5 pb-3">
        <span
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl"
          style={{ background: tint(color), color }}
        >
          <Icon size={18} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="truncate text-sm font-semibold text-fg">{data.label}</span>
          </div>
          <div className="line-clamp-2 text-xs leading-snug text-muted">
            {NODE_SUMMARIES[data.nodeType]}
          </div>
          {status && <StatusBadge status={status} />}
        </div>
      </div>
      {(detail || data.nodeType === 'branch') && (
        <div className="border-t border-line px-4 py-2 text-xs text-muted">
          <span
            className="mr-1.5 inline-block rounded-md px-1.5 py-0.5 text-[10px] font-semibold"
            style={{ background: tint(color, '14'), color }}
          >
            {NODE_LABELS[data.nodeType]}
          </span>
          <span className="align-middle">{detail}</span>
          {data.nodeType === 'branch' && <div className="h-7" />}
        </div>
      )}

      <div className="border-t border-line px-3 py-2 text-xs">
        {inputPorts(data.nodeType, kind).map((port) => {
          const conflict = port.id === 'attachment' ? 'documents' : port.id === 'documents' ? 'attachment' : null;
          const disabled = data.nodeType === 'llm' && conflict !== null && edges.some(
            (edge) => edge.target === id && portId(edge.targetHandle) === conflict,
          );
          const fixed = data.nodeType === 'end' && data.config.fixedText != null;
          return (
            <div key={`in-${port.id}`} className={`relative py-1 pl-2 ${disabled || fixed ? 'text-faint' : 'text-muted'}`} title={disabled ? '検索資料と添付ファイルは同時に使えません' : fixed ? '固定文を返すため入力は使いません' : port.description}>
              <Handle id={dataHandle(port.id)} type="target" position={Position.Left} style={{ left: -13 }} isConnectable={!disabled && !fixed} className="wf-handle" aria-label={`入力: ${port.label}`} />
              <strong>入力: {port.label}</strong><span className="block text-[10px]">{disabled ? '資料と添付は同時に使えません' : port.description}</span>
            </div>
          );
        })}
        {outputPorts(data.nodeType, kind).map((port) => (
          <div key={`out-${port.id}`} className="relative py-1 pr-2 text-right text-muted" title={port.description}>
            <Handle id={dataHandle(port.id)} type="source" position={Position.Right} style={{ right: -13 }} className="wf-handle" aria-label={`出力: ${port.label}`} />
            <strong>出力: {port.label}</strong><span className="block text-[10px]">{port.description}</span>
          </div>
        ))}
      </div>

      {data.nodeType === 'branch' ? (
        <>
          <Exit nodeId={id} handle="true" top="28px" label={`実行: ${HANDLE_LABELS.true}`} />
          <Exit nodeId={id} handle="false" top="56px" label={`実行: ${HANDLE_LABELS.false}`} />
        </>
      ) : (
        data.nodeType !== 'end' && <Exit nodeId={id} handle={null} top="28px" label="実行" />
      )}

      {isStart ? (
        <span
          className="absolute -top-2.5 -right-2.5 flex h-6 w-6 items-center justify-center rounded-full border border-line bg-surface text-faint opacity-0 shadow-sm transition group-hover:opacity-100"
          title={START_UNDELETABLE_REASON}
          aria-label={START_UNDELETABLE_REASON}
          role="img"
        >
          <LockIcon size={12} />
        </span>
      ) : (
        <button
          type="button"
          onClick={(event) => {
            event.stopPropagation();
            deleteNode(id);
          }}
          aria-label={`ノード「${data.label}」を削除`}
          title="ノードを削除"
          className="nodrag nopan absolute -top-2.5 -right-2.5 flex h-6 w-6 items-center justify-center rounded-full border border-line bg-surface text-muted opacity-0 shadow-sm transition group-hover:opacity-100 hover:border-red-400 hover:bg-red-50 hover:text-red-600 focus-visible:opacity-100 dark:hover:bg-red-500/15"
        >
          <CloseIcon size={12} />
        </button>
      )}
    </div>
  );
}
