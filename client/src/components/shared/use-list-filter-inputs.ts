import { useState } from 'react';

/** 一覧の検索と並べ替えを保持する。初期値や条件適用は各画面に任せる。 */
export function useListFilterInputs<Field, Order>(initialField: Field, initialOrder: Order) {
  const [searchQuery, setSearchQuery] = useState('');
  const [sortField, setSortField] = useState<Field>(initialField);
  const [sortOrder, setSortOrder] = useState<Order>(initialOrder);
  return { searchQuery, setSearchQuery, sortField, setSortField, sortOrder, setSortOrder };
}
