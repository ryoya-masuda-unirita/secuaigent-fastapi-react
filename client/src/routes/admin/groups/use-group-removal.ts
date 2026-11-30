import { useState } from 'react';

/** 対象の確認後に所属を解除し、成功時だけ選択とダイアログを閉じる。 */
export function useGroupRemoval({ remove, clearSelection, onSuccess, onError }: {
  remove: { isPending: boolean; mutateAsync: (ids: string[]) => Promise<unknown> };
  clearSelection: () => void;
  onSuccess: () => void;
  onError: () => void;
}) {
  const [removingIds, setRemovingIds] = useState<string[] | null>(null);
  const handleRemoveSubmit = async () => {
    if (!removingIds || remove.isPending) return;
    try {
      await remove.mutateAsync(removingIds);
      clearSelection();
      onSuccess();
      setRemovingIds(null);
    } catch {
      onError();
    }
  };
  return { removingIds, setRemovingIds, handleRemoveSubmit };
}
