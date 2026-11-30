import type { ComponentType } from 'react';

import type { NodeType } from '../api/types';
import { BranchIcon, DatabaseIcon, FlagIcon, PlayIcon, SearchIcon, SparklesIcon } from './icons';

/** 種類ごとのアイコンと色（カード・パレット・試し実行の記録で、同じものを使う）。 */
export const NODE_STYLES: Record<
  NodeType,
  { Icon: ComponentType<{ size?: number }>; color: string }
> = {
  start: { Icon: PlayIcon, color: '#10b981' },
  llm: { Icon: SparklesIcon, color: '#8b5cf6' },
  retrieval: { Icon: SearchIcon, color: '#f59e0b' },
  branch: { Icon: BranchIcon, color: '#0ea5e9' },
  embedding: { Icon: DatabaseIcon, color: '#14b8a6' },
  end: { Icon: FlagIcon, color: '#6366f1' },
};

/** 色を、透けさせた背景にする（#rrggbb に不透明度の 2 桁を付ける）。 */
export function tint(color: string, alpha = '1f'): string {
  return `${color}${alpha}`;
}

/** 設定欄の入力と見出しの見た目（サイドパネルでそろえる）。 */
export const FIELD_INPUT =
  'mt-1 w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-fg placeholder:text-faint focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20 disabled:opacity-60';
export const FIELD_LABEL = 'block text-xs font-medium text-muted';
