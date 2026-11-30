import { Pagination } from './pagination';

interface FilterPaginationProps {
  pageIndex: number;
  totalPages: number;
  countDisplay: string;
  onPageIndexChange: (page: number) => void;
}

/** 一覧の絞り込み欄に表示する、件数付きのページ送り。 */
export function FilterPagination({ pageIndex, totalPages, countDisplay, onPageIndexChange }: FilterPaginationProps) {
  return (
    <div className="flex items-center gap-3 w-full md:ml-auto md:w-auto justify-center md:justify-end">
      <Pagination
        totalPages={totalPages}
        useQueryParams={false}
        showPageSize={false}
        showPageNumbers={false}
        currentPageOverride={pageIndex}
        countDisplay={countDisplay}
        onPageChange={onPageIndexChange}
      />
    </div>
  );
}
