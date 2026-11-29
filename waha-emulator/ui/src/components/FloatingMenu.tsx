import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';

/** メニューを画面の端からはみ出さないように置くときの、余白。 */
const EDGE_MARGIN = 8;
const MENU_WIDTH = 240;

interface Props {
  x: number;
  y: number;
  label: string;
  onClose: () => void;
  children: ReactNode;
}

/** 指定の位置（画面の座標）に出すメニュー。外を押す・Esc で閉じる。 */
export function FloatingMenu({ x, y, label, onClose, children }: Props) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onPointerDown = (event: PointerEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) onClose();
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('pointerdown', onPointerDown, true);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('pointerdown', onPointerDown, true);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [onClose]);

  // 画面の下端で開いても、項目が画面の外に出ないよう、描いたあとの高さで上にずらす
  const [height, setHeight] = useState(0);
  useLayoutEffect(() => {
    setHeight(ref.current?.offsetHeight ?? 0);
  }, []);
  const left = Math.min(x, window.innerWidth - MENU_WIDTH - EDGE_MARGIN);
  const top = Math.min(y, window.innerHeight - height - EDGE_MARGIN);
  return (
    <div
      ref={ref}
      role="menu"
      aria-label={label}
      className="fixed z-50 w-60 overflow-hidden rounded-xl border border-line bg-surface p-1 shadow-xl"
      style={{ left: Math.max(EDGE_MARGIN, left), top: Math.max(EDGE_MARGIN, top) }}
    >
      {children}
    </div>
  );
}

interface ItemProps {
  onSelect: () => void;
  icon?: ReactNode;
  children: ReactNode;
  hint?: string;
  danger?: boolean;
  disabled?: boolean;
}

export function MenuItem({ onSelect, icon, children, hint, danger, disabled }: ItemProps) {
  return (
    <button
      type="button"
      role="menuitem"
      disabled={disabled}
      onClick={onSelect}
      className={`flex w-full items-start gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm transition disabled:cursor-not-allowed disabled:opacity-60 ${
        danger
          ? 'text-red-600 hover:bg-red-50 disabled:hover:bg-transparent dark:text-red-400 dark:hover:bg-red-500/10'
          : 'text-fg hover:bg-subtle'
      }`}
    >
      {icon && <span className="mt-0.5 shrink-0">{icon}</span>}
      <span className="min-w-0">
        <span className="block">{children}</span>
        {hint && <span className="block text-xs text-muted">{hint}</span>}
      </span>
    </button>
  );
}
