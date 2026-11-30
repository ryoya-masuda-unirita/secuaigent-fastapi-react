import { useTranslation } from 'react-i18next';
import { CircularLoading } from '@/components/shared/circular-loading';
import { Pagination } from '@/components/shared/pagination';

export function FeedbackListStatus({ loading, empty }: { loading: boolean; empty: boolean }) {
  const { t } = useTranslation();
  if (loading) return <div className="flex justify-center py-8"><CircularLoading /></div>;
  return empty ? <div className="px-4 py-8 text-center text-text-muted">{t('FEEDBACK.NO_DATA')}</div> : null;
}

export function FeedbackBottomPagination({ totalPages, currentPage, onPageChange }: {
  totalPages: number;
  currentPage: number;
  onPageChange: (page: number) => void;
}) {
  return (
    <div className="flex justify-center">
      <Pagination totalPages={totalPages} useQueryParams={false} showPageSize={false}
        showFirstLast={false} currentPageOverride={currentPage} onPageChange={onPageChange} />
    </div>
  );
}
