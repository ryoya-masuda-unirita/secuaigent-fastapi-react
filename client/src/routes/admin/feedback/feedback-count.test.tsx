import { describe, expect, test } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { mockApis, renderTab } from './feedback-list-test-helpers';

describe('回答数一覧タブ', () => {
    test('並べ替えの項目にユーザー表示名順を出さないこと', async () => {
      mockApis();
      await renderTab('count', '管理画面側の名前');

      await userEvent.click(screen.getByTestId('feedback-sort-trigger'));
      const fieldOptions = await screen.findAllByTestId('feedback-sort-field-option');

      expect(fieldOptions.map((option) => option.textContent)).toEqual([
        'FEEDBACK.SORT_BY_UPDATED',
        'FEEDBACK.SORT_BY_ACCURACY_COUNT',
        'FEEDBACK.SORT_BY_SAT1',
        'FEEDBACK.SORT_BY_SAT2',
        'FEEDBACK.SORT_BY_SAT3',
        'FEEDBACK.SORT_BY_SAT4',
        'FEEDBACK.SORT_BY_SAT5',
      ]);
    });

    test('ユーザーごとの回答数が表示され、表示名はユーザー管理の値を使うこと', async () => {
      mockApis();
      await renderTab('count', '管理画面側の名前');

      expect(screen.queryByText('feedback側の名前')).not.toBeInTheDocument();
      // 更新日時のあと、精度評価数・満足度 1〜5（poor → excellent の順）の回答数が並ぶ
      const row = screen.getByText('管理画面側の名前').closest('.table-list-row') as HTMLElement;
      const cells = Array.from(row.querySelectorAll('.table-list-date')).map(
        (cell) => cell.textContent,
      );
      expect(cells).toEqual(['2026/11/03 08:30', '7', '1', '2', '3', '4', '5']);
    });

    test('初期表示では更新日時の降順で 1 ページ目を 5 件取得すること', async () => {
      const log = mockApis();
      await renderTab('count', '管理画面側の名前');

      const params = log.users[0];
      expect(params.get('page')).toBe('0');
      expect(params.get('size')).toBe('5');
      expect(params.get('sortField')).toBe('updatedAt');
      expect(params.get('sortOrder')).toBe('desc');
      expect(params.has('responseStatus')).toBe(false);
      expect(params.has('satisfaction')).toBe(false);
    });

    test('回答状況で絞り込むと responseStatus を付けて取得し直すこと', async () => {
      const log = mockApis();
      await renderTab('count', '管理画面側の名前');

      await userEvent.click(screen.getByText('FEEDBACK.ALL_RESPONSES'));
      await userEvent.click(await screen.findByRole('option', { name: 'FEEDBACK.NO_RESPONSE' }));

      await waitFor(() =>
        expect(log.users.some((p) => p.get('responseStatus') === 'no_response')).toBe(true),
      );
    });

    test('満足度で絞り込むと satisfaction を付けて取得し直すこと', async () => {
      const log = mockApis();
      await renderTab('count', '管理画面側の名前');

      await userEvent.click(screen.getByText('FEEDBACK.ALL_SATISFACTION'));
      await userEvent.click(await screen.findByRole('option', { name: '★★★★★' }));

      await waitFor(() =>
        expect(log.users.some((p) => p.get('satisfaction') === 'star5')).toBe(true),
      );
    });
  });
