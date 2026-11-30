import { useState } from 'react';

/** 追加候補の読込・選択・送信とダイアログの開閉を3つの所属タブで共通にする。 */
export function useGroupAddition<T>({
  load,
  add,
  onSuccess,
  onError,
}: {
  load: () => Promise<T[]>;
  add: { isPending: boolean; mutateAsync: (ids: string[]) => Promise<unknown> };
  onSuccess: () => void;
  onError: () => void;
}) {
  const [addOptions, setAddOptions] = useState<T[] | null>(null);
  const [addSelection, setAddSelection] = useState<string[]>([]);

  const handleOpenAdd = async () => {
    setAddSelection([]);
    setAddOptions(await load());
  };

  const handleAddSubmit = async () => {
    if (add.isPending || addSelection.length === 0) return;
    try {
      await add.mutateAsync(addSelection);
      onSuccess();
      setAddOptions(null);
    } catch {
      onError();
    }
  };

  return { addOptions, setAddOptions, addSelection, setAddSelection, handleOpenAdd, handleAddSubmit };
}
