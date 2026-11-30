import { useState } from 'react';

/** 絞り込み・並べ替えの変更時は、各一覧で同じく最初のページへ戻す。 */
export function useFeedbackListState() {
  const [sortField, setSortField] = useState<string | null>('updatedAt');
  const [sortOrder, setSortOrder] = useState<string | null>('desc');
  const [currentPage, setCurrentPage] = useState(1);

  const changeFilter = (apply: () => void) => {
    apply();
    setCurrentPage(1);
  };

  return { sortField, setSortField, sortOrder, setSortOrder, currentPage, setCurrentPage, changeFilter };
}
