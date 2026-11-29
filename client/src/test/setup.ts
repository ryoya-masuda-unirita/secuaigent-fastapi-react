import '@testing-library/jest-dom';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll } from 'vitest';
import { cleanup, configure } from '@testing-library/react';
import { handlers } from '@/mocks/handlers';

// 全体実行（ファイルを並列に走らせる）では負荷で描画が遅れ、既定の 1 秒では findBy・waitFor が
// タイムアウトして不安定になる（#397）。期待値は変えず、待つ上限だけを伸ばす。
const ASYNC_UTIL_TIMEOUT_MS = 5000;
configure({ asyncUtilTimeout: ASYNC_UTIL_TIMEOUT_MS });

export const server = setupServer(...handlers);

beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));
afterEach(() => {
  cleanup();
  server.resetHandlers();
  sessionStorage.clear();
  // フィードバックの追加学習は途中の操作を localStorage に残すため、テストの間で持ち越さない
  localStorage.clear();
});
afterAll(() => server.close());

// sessionStorage mock
const sessionStorageMock = (() => {
  let store: Record<string, string> = {};
  return {
    getItem: (key: string) => store[key] ?? null,
    setItem: (key: string, value: string) => { store[key] = value; },
    removeItem: (key: string) => { delete store[key]; },
    clear: () => { store = {}; },
  };
})();

Object.defineProperty(window, 'sessionStorage', {
  value: sessionStorageMock,
});

// jsdom には Web Locks API（navigator.locks）が無い。追加学習の操作の排他に使うため、同じタブの中だけで
// 名前ごとに順番待ちする最小限の実装を入れる（ifAvailable は、使用中なら null を渡してすぐ呼ぶ）
if (!('locks' in navigator)) {
  const tails = new Map<string, Promise<unknown>>();
  const held = new Set<string>();
  type LockCallback = (lock: { name: string } | null) => unknown;
  const request = (name: string, optionsOrCallback: unknown, maybeCallback?: LockCallback) => {
    const options = (typeof optionsOrCallback === 'function' ? {} : optionsOrCallback) as {
      ifAvailable?: boolean;
    };
    const callback = (maybeCallback ?? optionsOrCallback) as LockCallback;
    if (options.ifAvailable && held.has(name)) return Promise.resolve(callback(null));
    const previous = tails.get(name) ?? Promise.resolve();
    const run = previous
      .catch(() => undefined)
      .then(async () => {
        held.add(name);
        try {
          return await callback({ name });
        } finally {
          held.delete(name);
        }
      });
    tails.set(name, run);
    return run;
  };
  Object.defineProperty(navigator, 'locks', { value: { request }, configurable: true });
}
