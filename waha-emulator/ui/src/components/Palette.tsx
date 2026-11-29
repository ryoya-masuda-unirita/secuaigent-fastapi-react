import { useState } from 'react';

import type { NodeType } from '../api/types';
import { NODE_DESCRIPTIONS, NODE_LABELS, NODE_SUMMARIES, PALETTE_TYPES } from '../editor/model';
import { PALETTE_MIME } from '../editor/context';
import { GripIcon, SearchIcon } from './icons';
import { NODE_STYLES, tint } from './nodeStyle';

interface Props {
  /** クリックで足す（キャンバスの中ほどに置く）。 */
  onAdd: (type: NodeType) => void;
}

const TIPS = [
  'ドラッグしてキャンバスに置く（クリックでも足せます）',
  'ノードの右の点から、次のノードの左の点へ線を引く。前の出力がそのまま次に渡ります',
  '線・ノードにカーソルを置くと × で消せます。右クリックでも消せます',
  '出口の ＋ や、線の途中の ＋ から、つないだまま足せます',
];

/** 左のパレット。検索でしぼり、ドラッグかクリックでノードを足す。 */
export function Palette({ onAdd }: Props) {
  const [query, setQuery] = useState('');
  const keyword = query.trim().toLowerCase();
  const matched = PALETTE_TYPES.filter((type) =>
    [NODE_LABELS[type], NODE_SUMMARIES[type], NODE_DESCRIPTIONS[type], type].some((text) =>
      text.toLowerCase().includes(keyword),
    ),
  );

  return (
    <aside
      aria-label="ノードのパレット"
      className="flex h-full w-64 shrink-0 flex-col border-r border-line bg-surface"
    >
      <div className="px-4 pt-4 pb-3">
        <h2 className="mb-2.5 text-xs font-semibold tracking-wide text-muted">ノード</h2>
        <label className="relative block">
          <SearchIcon
            size={14}
            className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-faint"
          />
          <input
            type="search"
            aria-label="ノードを検索"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="検索"
            className="w-full rounded-lg border border-line bg-subtle py-2 pr-3 pl-8 text-sm text-fg placeholder:text-faint focus:border-primary focus:bg-surface focus:outline-none"
          />
        </label>
      </div>
      <ul className="flex-1 space-y-1.5 overflow-y-auto px-3 pb-3">
        {matched.length === 0 && (
          <li className="px-2 py-6 text-center text-sm text-muted">見つかりません</li>
        )}
        {matched.map((type) => {
          const { Icon, color } = NODE_STYLES[type];
          return (
            <li key={type}>
              <button
                type="button"
                draggable
                onDragStart={(event) => {
                  event.dataTransfer.setData(PALETTE_MIME, type);
                  event.dataTransfer.effectAllowed = 'copy';
                }}
                onClick={() => onAdd(type)}
                title={NODE_DESCRIPTIONS[type]}
                aria-label={`${NODE_LABELS[type]}を足す`}
                className="group flex w-full cursor-grab items-center gap-3 rounded-xl border border-transparent px-2.5 py-2 text-left transition hover:border-line hover:bg-subtle active:cursor-grabbing"
              >
                <span
                  className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl"
                  style={{ background: tint(color), color }}
                >
                  <Icon size={17} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium text-fg">{NODE_LABELS[type]}</span>
                  <span className="block text-xs leading-snug text-muted">
                    {NODE_SUMMARIES[type]}
                  </span>
                </span>
                <GripIcon
                  size={14}
                  className="text-faint opacity-0 transition group-hover:opacity-100"
                />
              </button>
            </li>
          );
        })}
      </ul>
      <div className="border-t border-line px-4 py-3">
        <h3 className="mb-1.5 text-xs font-semibold text-muted">使い方</h3>
        <ul className="space-y-1 text-xs leading-relaxed text-muted">
          {TIPS.map((tip) => (
            <li key={tip} className="flex gap-1.5">
              <span className="text-faint">•</span>
              <span>{tip}</span>
            </li>
          ))}
        </ul>
      </div>
    </aside>
  );
}
