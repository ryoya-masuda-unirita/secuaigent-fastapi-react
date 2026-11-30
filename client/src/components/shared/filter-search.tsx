import type { ReactNode } from 'react';
import { SearchInput } from './search-input';

/** 絞り込み欄の検索入力。各画面のラベル・プレースホルダーはそのまま渡す。 */
export function FilterSearch({ label, labelClassName, value, placeholder, dataTestid, onValueChange }: {
  label: ReactNode;
  labelClassName: string;
  value: string;
  placeholder: string;
  dataTestid?: string;
  onValueChange: (value: string) => void;
}) {
  return (
    <div className="flex flex-col gap-1 items-start w-full md:w-auto">
      <span className={labelClassName}>{label}</span>
      <SearchInput
        className="md:w-40 w-full"
        size="small"
        value={value}
        placeholder={placeholder}
        dataTestid={dataTestid}
        onValueChange={onValueChange}
      />
    </div>
  );
}
