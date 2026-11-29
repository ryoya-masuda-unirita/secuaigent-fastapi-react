import { useCallback, useEffect, useState } from 'react';

export type Theme = 'light' | 'dark';

const STORAGE_KEY = 'waha-editor-theme';
const DARK_QUERY = '(prefers-color-scheme: dark)';

/** 選んだテーマ（覚えていなければ、OS の設定）。保存できない環境（プライベートモードなど）では、OS に合わせる。 */
function initialTheme(): Theme {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (stored === 'light' || stored === 'dark') return stored;
  } catch {
    // 読めないときは、OS の設定に合わせる
  }
  return window.matchMedia?.(DARK_QUERY).matches ? 'dark' : 'light';
}

/** ライト／ダークの切り替え。`<html>` の class に付け、選んだものを覚える。 */
export function useTheme() {
  const [theme, setTheme] = useState<Theme>(initialTheme);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
    document.documentElement.style.colorScheme = theme;
  }, [theme]);

  const toggle = useCallback(() => {
    setTheme((current) => {
      const next = current === 'dark' ? 'light' : 'dark';
      try {
        window.localStorage.setItem(STORAGE_KEY, next);
      } catch {
        // 覚えられなくても、切り替えはする
      }
      return next;
    });
  }, []);

  return { theme, toggle };
}
