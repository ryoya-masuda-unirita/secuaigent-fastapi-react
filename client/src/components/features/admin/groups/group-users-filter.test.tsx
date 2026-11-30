import { describe, expect, test } from 'vitest';
import { FILTER_COMMON_PROPS, openSortFieldLabels } from '@/test/sort-menu';
import { GroupUsersFilter } from './group-users-filter';

describe('チーム詳細のユーザー一覧の絞り込み', () => {
  // NAW-1484: 名前は照合順序で読みの順に並ばないため、並べ替えの選択肢から名前系を外した
  test('チーム詳細のユーザーの並べ替えにユーザー表示名順がなく、追加日時・権限を選べること', async () => {
    expect(await openSortFieldLabels(<GroupUsersFilter {...FILTER_COMMON_PROPS} />)).toEqual([
      'GROUPS.SORT_BY_ADDED',
      'GROUPS.SORT_BY_ROLE',
    ]);
  });
});
