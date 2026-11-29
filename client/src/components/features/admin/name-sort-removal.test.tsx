import type { ReactElement } from 'react';
import { describe, expect, test, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { GroupAssistantsFilter } from './groups/group-assistants-filter';
import { GroupListFilter } from './groups/group-list-filter';
import { GroupTemplatesFilter } from './groups/group-templates-filter';
import { GroupUsersFilter } from './groups/group-users-filter';
import { TemplateListFilter } from './templates/template-list-filter';

// NAW-1484: 名前は照合順序で読みの順に並ばないため、一覧の並べ替えの選択肢から名前系を外した

/** 並べ替えの方向（昇順・降順）の選択肢。項目の選択肢と同じメニューに並ぶため除く */
const ORDER_LABEL_PATTERN = /(SORT_)?(ASC|DESC)$/;

const COMMON_PROPS = {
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
async function openSortFields(ui: ReactElement): Promise<string[]> {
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

describe('一覧の並べ替えから名前系の選択肢を外す（NAW-1484）', () => {
  test('テンプレート管理の並べ替えにテンプレート名順がなく、更新日時順だけを選べること', async () => {
    expect(await openSortFields(<TemplateListFilter {...COMMON_PROPS} teams={[]} />)).toEqual([
      'TEMPLATES.SORT_BY_UPDATED',
    ]);
  });

  test('チーム管理の並べ替えにチーム名順がなく、更新日時順だけを選べること', async () => {
    expect(await openSortFields(<GroupListFilter {...COMMON_PROPS} />)).toEqual(['GROUPS.SORT_BY_UPDATED']);
  });

  test('チーム詳細のユーザーの並べ替えにユーザー表示名順がなく、追加日時・権限を選べること', async () => {
    expect(await openSortFields(<GroupUsersFilter {...COMMON_PROPS} />)).toEqual([
      'GROUPS.SORT_BY_ADDED',
      'GROUPS.SORT_BY_ROLE',
    ]);
  });

  test('チーム詳細のアシスタントの並べ替えにアシスタント表示名順・カテゴリ順がなく、追加日時・接続サーバーを選べること', async () => {
    expect(await openSortFields(<GroupAssistantsFilter {...COMMON_PROPS} />)).toEqual([
      'TEAM.ASSISTANT.SORT_BY_ADDED',
      'TEAM.ASSISTANT.SORT_BY_SERVER',
    ]);
  });

  test('チーム詳細のテンプレートの並べ替えにテンプレート名順がなく、追加日時順だけを選べること', async () => {
    expect(await openSortFields(<GroupTemplatesFilter {...COMMON_PROPS} />)).toEqual([
      'TEAM.TEMPLATE.SORT_BY_ADDED',
    ]);
  });
});
