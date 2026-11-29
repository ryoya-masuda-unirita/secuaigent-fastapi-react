import { Handle, Position, type NodeProps } from '@xyflow/react';

import type { NodeType } from '../api/types';
import { NODE_DESCRIPTIONS, NODE_IO, NODE_LABELS, type FlowNode } from '../editor/model';

/** 種類ごとのアイコンと色（入力・処理・分岐・出力を見分ける）。 */
const STYLES: Record<NodeType, { icon: string; accent: string }> = {
  start: { icon: '▶', accent: 'border-emerald-500 bg-emerald-50' },
  llm: { icon: '✦', accent: 'border-amber-500 bg-amber-50' },
  retrieval: { icon: '🔎', accent: 'border-orange-500 bg-orange-50' },
  branch: { icon: '⑂', accent: 'border-sky-500 bg-sky-50' },
  end: { icon: '■', accent: 'border-violet-500 bg-violet-50' },
};

function names(items: readonly { name: string }[]): string {
  return items.map((item) => item.name).join('・');
}

export function WorkflowNode({ id, data, selected }: NodeProps<FlowNode>) {
  const style = STYLES[data.nodeType];
  const io = NODE_IO[data.nodeType];
  const ring = selected ? 'ring-2 ring-blue-500' : '';
  return (
    <div
      className={`relative w-52 rounded-md border-2 px-3 py-2 shadow-sm ${style.accent} ${ring}`}
      data-testid={`node-${data.nodeType}`}
      data-node-id={id}
      title={NODE_DESCRIPTIONS[data.nodeType]}
    >
      {data.nodeType !== 'start' && <Handle type="target" position={Position.Left} />}
      <div className="flex items-center gap-2">
        <span aria-hidden="true" className="text-lg">
          {style.icon}
        </span>
        <div className="min-w-0">
          <div className="truncate text-sm font-semibold">{data.label}</div>
          <div className="text-xs text-slate-500">{NODE_LABELS[data.nodeType]}</div>
        </div>
      </div>
      <dl className="mt-1 space-y-0.5 border-t border-slate-300/60 pt-1 text-[11px] leading-tight text-slate-600">
        {io.inputs.length > 0 && (
          <div className="flex gap-1">
            <dt className="shrink-0 font-semibold">入力</dt>
            <dd>{names(io.inputs)}</dd>
          </div>
        )}
        <div className="flex gap-1">
          <dt className="shrink-0 font-semibold">出力</dt>
          <dd>{names(io.outputs)}</dd>
        </div>
      </dl>
      {data.nodeType === 'branch' ? (
        <>
          <Handle id="true" type="source" position={Position.Right} style={{ top: '30%' }} />
          <span className="absolute -right-8 top-[18%] text-[10px] font-semibold text-emerald-700">
            はい
          </span>
          <Handle id="false" type="source" position={Position.Right} style={{ top: '70%' }} />
          <span className="absolute -right-10 top-[58%] text-[10px] font-semibold text-rose-700">
            いいえ
          </span>
        </>
      ) : (
        data.nodeType !== 'end' && <Handle type="source" position={Position.Right} />
      )}
    </div>
  );
}
