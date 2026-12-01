import type { Connection, Edge } from '@xyflow/react';
import type { NodeConfig, PropertyCatalog } from '../api/types';
import { NODE_DESCRIPTIONS, NODE_LABELS, START_UNDELETABLE_REASON, type FlowNode } from '../editor/model';
import { CloseIcon, LockIcon, TrashIcon } from './icons';
import { NODE_STYLES, tint } from './nodeStyle';
import { NodePanels } from './NodePanels';
import { NodeInputs } from './NodeInputs';

interface Props {
  node: FlowNode | null;
  nodes: FlowNode[];
  edges: Edge[];
  catalog: PropertyCatalog | null;
  onLabelChange: (id: string, label: string) => void;
  onConfigChange: (id: string, patch: Partial<NodeConfig>) => void;
  onConnectInput?: (connection: Connection) => unknown;
  onClearInput?: (id: string, input: string) => void;
  onDelete?: (id: string) => void;
  onClose?: () => void;
}

/** 右のサイドパネル。選んだノードの入力・出力・接続先・詳細設定。 */
export function PropertyPanel({
  node,
  nodes,
  edges,
  catalog,
  onLabelChange,
  onConfigChange,
  onConnectInput,
  onClearInput,
  onDelete,
  onClose,
}: Props) {
  if (!node) {
    return (
      <aside
        aria-label="プロパティ"
        className="flex h-full w-[380px] shrink-0 flex-col items-center justify-center border-l border-line bg-surface p-8 text-center text-sm text-muted"
      >
        ノードを選ぶと、ここで、そのノードの入力・出力・接続先を見て編集できます。
      </aside>
    );
  }

  const { nodeType } = node.data;
  const { Icon, color } = NODE_STYLES[nodeType];
  const isStart = nodeType === 'start';

  return (
    <aside
      aria-label="プロパティ"
      className="wf-drawer flex h-full w-[380px] shrink-0 flex-col border-l border-line bg-surface"
    >
      <div className="flex items-start gap-3 px-5 pt-5 pb-4">
        <span
          className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl"
          style={{ background: tint(color), color }}
        >
          <Icon size={20} />
        </span>
        <div className="min-w-0 flex-1">
          <input
            aria-label="ノードの名前"
            value={node.data.label}
            onChange={(event) => onLabelChange(node.id, event.target.value)}
            className="-mx-1.5 w-full rounded-md border border-transparent bg-transparent px-1.5 py-0.5 text-base font-semibold text-fg hover:border-line focus:border-primary focus:outline-none"
          />
          <div className="mt-0.5 flex items-center gap-1.5 text-xs text-muted">
            <span className="font-medium" style={{ color }}>
              {NODE_LABELS[nodeType]}ノード
            </span>
            <span className="text-faint">·</span>
            <span className="font-mono">{node.id}</span>
          </div>
        </div>
        {isStart ? (
          <span
            title={START_UNDELETABLE_REASON}
            className="rounded-lg p-2 text-faint"
            role="img"
            aria-label={START_UNDELETABLE_REASON}
          >
            <LockIcon size={16} />
          </span>
        ) : (
          onDelete && (
            <button
              type="button"
              onClick={() => onDelete(node.id)}
              aria-label="このノードを削除"
              title="このノードを削除"
              className="rounded-lg p-2 text-muted hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-500/15"
            >
              <TrashIcon size={16} />
            </button>
          )
        )}
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            aria-label="パネルを閉じる"
            className="rounded-lg p-2 text-muted hover:bg-subtle hover:text-fg"
          >
            <CloseIcon size={16} />
          </button>
        )}
      </div>
      <p className="px-5 pb-4 text-xs leading-relaxed text-muted">{NODE_DESCRIPTIONS[nodeType]}</p>

      <div className="flex-1 overflow-y-auto pb-6">
        {onConnectInput && onClearInput && <NodeInputs node={node} nodes={nodes} edges={edges} onConnect={onConnectInput} onClear={onClearInput} />}
        <NodePanels node={node} nodes={nodes} edges={edges} catalog={catalog} onConfigChange={onConfigChange} />
      </div>
    </aside>
  );
}
