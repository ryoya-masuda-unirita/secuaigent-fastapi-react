import { describe, expect, test, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import ja from '../../../../../public/i18n/ja.json';
import en from '../../../../../public/i18n/en.json';
import { FILTER_COMMON_PROPS, openSortFieldLabels } from '@/test/sort-menu';
import { GroupTemplatesFilter } from './group-templates-filter';

/**
 * 所属テンプレートの絞り込みを描画する。
 */
function renderFilter() {
  render(
    <MemoryRouter>
      <GroupTemplatesFilter
        pageIndex={0}
        totalPages={1}
        countDisplay=""
        onPageIndexChange={vi.fn()}
        onFilterChange={vi.fn()}
      />
    </MemoryRouter>,
  );
}

// NAW-1487: 所属テンプレートの並べ替えは、チームに追加した日時（addedAt）を表す。
// テストの t() は翻訳キーをそのまま返すため、文言は i18n の JSON を直接見て確かめる
describe('所属テンプレートの絞り込み', () => {
  test('追加日時の文言は日本語で「追加日時順」「追加日時」、英語で "By Date Added" "Added At" であること', () => {
    expect(ja.TEAM.TEMPLATE.SORT_BY_ADDED).toBe('追加日時順');
    expect(ja.TEAM.TEMPLATE.ADDED_AT).toBe('追加日時');
    expect(en.TEAM.TEMPLATE.SORT_BY_ADDED).toBe('By Date Added');
    expect(en.TEAM.TEMPLATE.ADDED_AT).toBe('Added At');
  });

  test('並べ替えを選ぶ前は、一覧の初期の並びである追加日時順と表示されること', () => {
    renderFilter();

    expect(screen.getByTestId('admin-groups-template-sort-trigger')).toHaveTextContent(
      'TEAM.TEMPLATE.SORT_BY_ADDED',
    );
  });

  test('並べ替えの選択肢は追加日時順だけであること', async () => {
    renderFilter();

    await userEvent.click(screen.getByTestId('admin-groups-template-sort-trigger'));

    const labels = (await screen.findAllByTestId('admin-groups-template-sort-field-option')).map((el) =>
      el.textContent?.trim(),
    );
    expect(labels).toEqual(['TEAM.TEMPLATE.SORT_BY_ADDED']);
  });

  // NAW-1484: 名前は照合順序で読みの順に並ばないため、並べ替えの選択肢から名前系を外した
  test('チーム詳細のテンプレートの並べ替えにテンプレート名順がなく、追加日時順だけを選べること', async () => {
    expect(await openSortFieldLabels(<GroupTemplatesFilter {...FILTER_COMMON_PROPS} />)).toEqual([
      'TEAM.TEMPLATE.SORT_BY_ADDED',
    ]);
  });
});
