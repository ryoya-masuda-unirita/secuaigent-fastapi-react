import type { ReactElement } from 'react';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { vi } from 'vitest';

/** 並べ替えの方向（昇順・降順）の選択肢。項目の選択肢と同じメニューに並ぶため除く */
const ORDER_LABEL_PATTERN = /(SORT_)?(ASC|DESC)$/;

/** 一覧の絞り込み部品に共通の props（ページ送り・絞り込みの通知） */
export const FILTER_COMMON_PROPS = {
  pageIndex: 0,
  totalPages: 1,
  countDisplay: '',
  onPageIndexChange: vi.fn(),
  onFilterChange: vi.fn(),
};

/**
 * 絞り込み部品を描画し、並べ替えのメニューを開いて項目の選択肢の表示名を返す。
 *
 * Parameters
 * ----------
 * ui : ReactElement
 *     描画する絞り込み部品
 *
 * Returns
 * -------
 * Promise<string[]>
 *     並べ替えの項目の選択肢の表示名（翻訳キー）。方向の選択肢は含まない
 */
export async function openSortFieldLabels(ui: ReactElement): Promise<string[]> {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
  const user = userEvent.setup();
  // 並べ替えの部品は絞り込みの右端にあり、メニューを開くボタンの最後になる
  const triggers = screen
    .getAllByRole('button')
    .filter((element) => element.getAttribute('aria-haspopup') === 'menu');
  await user.click(triggers[triggers.length - 1]);
  const menu = await screen.findByRole('menu');
  return within(menu)
    .getAllByRole('menuitemradio')
    .map((option) => option.textContent ?? '')
    .filter((label) => !ORDER_LABEL_PATTERN.test(label));
}
