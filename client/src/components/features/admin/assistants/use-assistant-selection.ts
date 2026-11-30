import { useEffect, useState } from 'react';

/** アシスタント・カテゴリの一覧で、選択状態と親画面への通知を揃える。 */
export function useAssistantSelection(itemCount: number, onSelectionActiveChange: (active: boolean) => void) {
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const allSelected = itemCount > 0 && selectedIds.length === itemCount;
  const someSelected = selectedIds.length > 0 && !allSelected;

  useEffect(() => {
    onSelectionActiveChange(selectedIds.length > 0);
  }, [selectedIds.length, onSelectionActiveChange]);

  const toggleSelected = (id: string, checked: boolean) =>
    setSelectedIds((prev) => (checked ? [...prev, id] : prev.filter((selected) => selected !== id)));

  return { selectedIds, setSelectedIds, allSelected, someSelected, toggleSelected };
}
