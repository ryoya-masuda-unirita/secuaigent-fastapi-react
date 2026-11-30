import { describe, expect, test } from 'vitest';
import { FILTER_COMMON_PROPS, openSortFieldLabels } from '@/test/sort-menu';
import { GroupListFilter } from './group-list-filter';

describe('チーム管理の絞り込み', () => {
  // NAW-1484: 名前は照合順序で読みの順に並ばないため、並べ替えの選択肢から名前系を外した
  test('チーム管理の並べ替えにチーム名順がなく、更新日時順だけを選べること', async () => {
    expect(await openSortFieldLabels(<GroupListFilter {...FILTER_COMMON_PROPS} />)).toEqual([
      'GROUPS.SORT_BY_UPDATED',
    ]);
  });
});
