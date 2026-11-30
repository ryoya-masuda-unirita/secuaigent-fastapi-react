export type PanelSize = 'default' | 'big' | 'full';

export interface ListStyle {
  top?: string;
  bottom?: string;
  left?: string;
  right?: string;
  width?: string;
  maxHeight?: string;
  opacity?: string;
}

const LIST_GAP_PX = 4;
const VIEWPORT_MARGIN_PX = 8;
const PANEL_WIDTH_DEFAULT_PX = 240;
const PANEL_WIDTH_BIG_PX = 280;
/** 下の余白がこれ未満で、上の方が広ければ上に開く */
const OPEN_UPWARD_THRESHOLD_PX = 200;
const LIST_MIN_HEIGHT_PX = 120;


/**
 * 閉じている間に隠したチップ・入力欄と `+N` バッジを元に戻す。
 * 隠れたままだと入力欄にフォーカスできず、名前で絞り込めない。
 */
export function restoreChips(row: HTMLDivElement | null, input: HTMLInputElement | null) {
  if (!row) return;
  row.querySelectorAll<HTMLElement>('[data-chip-el]').forEach((el) => el.removeAttribute('hidden'));
  row.querySelectorAll<HTMLElement>('[data-overflow-badge-el]').forEach((el) => el.remove());
  input?.removeAttribute('hidden');
}

/**
 * 閉じているとき、1 行目に収まらないチップを隠して `+N` バッジを出す。
 * 実際の折り返し位置を測る必要があるため、移植元と同じく描画後の DOM を直接操作する。
 */
export function recalcChipOverflow(row: HTMLDivElement | null, input: HTMLInputElement | null, isOpen: boolean) {
  if (!row) return;
  restoreChips(row, input);
  if (isOpen) return;
  const chips = Array.from(row.querySelectorAll<HTMLElement>('[data-chip-el]'));
  if (chips.length === 0) {
    if (input) input.removeAttribute('hidden');
    return;
  }
  if (!row.clientWidth) return; // 非表示のコンテナでは測れない
  if (input) input.setAttribute('hidden', '');
  // チップを隠して 1 行に収まると、欄の中で上下中央に寄って位置が変わる。
  // 最初に測った位置と比べ続けると、2 つ目以降がすべて +N になるため、毎回 1 つ目の今の位置と比べる
  const wrapped = (el: HTMLElement) => el.offsetTop > chips[0].offsetTop;
  let hiddenCount = 0;
  for (let i = 1; i < chips.length; i++) {
    if (wrapped(chips[i])) {
      chips[i].setAttribute('hidden', '');
      hiddenCount++;
    }
  }
  if (hiddenCount > 0) {
    const badge = document.createElement('span');
    badge.className = 'combobox-overflow-badge';
    badge.textContent = `+${hiddenCount}`;
    badge.setAttribute('data-overflow-badge-el', '');
    row.insertBefore(badge, input ?? null);
    // バッジ自体が折り返したら、収まるまで末尾のチップを 1 つずつ隠す
    while (hiddenCount < chips.length && wrapped(badge)) {
      let lastVisibleIdx = -1;
      for (let i = chips.length - 1; i >= 0; i--) {
        if (!chips[i].hasAttribute('hidden')) {
          lastVisibleIdx = i;
          break;
        }
      }
      if (lastVisibleIdx <= 0) break;
      chips[lastVisibleIdx].setAttribute('hidden', '');
      hiddenCount++;
      badge.textContent = `+${hiddenCount}`;
    }
  }
}

export function positionList(isMobile: boolean, panelSize: PanelSize, host: HTMLFieldSetElement | null, list: HTMLDivElement | null): ListStyle | undefined {
  if (isMobile) {
    // モバイルは CSS で画面下のシートになるので、表示するだけでよい
    return { opacity: '1' };
  }
  const trigger = host?.querySelector<HTMLElement>('[data-cmulti-trigger]');
  if (!list || !trigger) return;
  const rect = trigger.getBoundingClientRect();
  const spaceBelow = window.innerHeight - rect.bottom - VIEWPORT_MARGIN_PX;
  const spaceAbove = rect.top - VIEWPORT_MARGIN_PX;
  let width = PANEL_WIDTH_DEFAULT_PX;
  if (panelSize === 'full') width = rect.width;
  else if (panelSize === 'big') width = PANEL_WIDTH_BIG_PX;
  let left = rect.left;
  if (left + width > window.innerWidth - VIEWPORT_MARGIN_PX) left = window.innerWidth - width - VIEWPORT_MARGIN_PX;
  if (left < VIEWPORT_MARGIN_PX) left = VIEWPORT_MARGIN_PX;
  const openUpward = spaceBelow < OPEN_UPWARD_THRESHOLD_PX && spaceAbove > spaceBelow;
  const maxHeight = Math.max(openUpward ? spaceAbove : spaceBelow, LIST_MIN_HEIGHT_PX);
  const style =
    openUpward
      ? {
          top: '',
          bottom: `${window.innerHeight - rect.top + LIST_GAP_PX}px`,
          left: `${left}px`,
          right: 'auto',
          width: `${width}px`,
          maxHeight: `${maxHeight}px`,
          opacity: '1',
        }
      : {
          top: `${rect.bottom}px`,
          bottom: '',
          left: `${left}px`,
          right: 'auto',
          width: `${width}px`,
          maxHeight: `${maxHeight}px`,
          opacity: '1',
        };
  // ダイアログ内でも切り取られないよう、画面基準で配置する
  list.style.position = 'fixed';
  list.style.right = 'auto';
  return style;
}
