import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';

/** 画面を離れた時の条件リセットと、現在ページの選択・件数を各タブで揃える。 */
export function useGroupDetailList<T extends { id: string }>({
  groupId,
  reset,
  items,
  selectedIds,
  totalItems,
  pageIndex,
  pageSize,
}: {
  groupId: string;
  reset: () => void;
  items: T[];
  selectedIds: ReadonlySet<string>;
  totalItems: number;
  pageIndex: number;
  pageSize: number;
}) {
  const { t } = useTranslation();
  useEffect(() => reset, [groupId, reset]);

  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));
  const from = (pageIndex - 1) * pageSize + 1;
  const to = Math.min(pageIndex * pageSize, totalItems);
  const countDisplay = totalItems === 0 ? '' : t('GROUPS.PAGE_COUNT', { from, to, total: totalItems });
  const selectedItems = items.filter((item) => selectedIds.has(item.id));
  return {
    totalPages,
    countDisplay,
    someSelected: selectedItems.length > 0,
    allSelected: items.length > 0 && selectedItems.length === items.length,
  };
}
