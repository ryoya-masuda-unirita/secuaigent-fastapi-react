import { describe, expect, test } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { FIXTURE_TENANT_ADMIN, renderApp, setAuthUser } from '@/test/render-app';
import { mockApis } from './feedback-list-test-helpers';

describe('AdminFeedbackListPage', () => {
  describe('タブ', () => {
    test('タブの指定がなければ回答精度評価タブを表示し、タブで切り替えられること', async () => {
      mockApis();
      setAuthUser(FIXTURE_TENANT_ADMIN);
      const { router } = renderApp('/admin/feedback');

      expect(await screen.findByText('FEEDBACK.ACCURACY_DESCRIPTION')).toBeInTheDocument();
      await waitFor(() => expect(router.state.location.search).toBe('?tab=accuracy'));

      await userEvent.click(screen.getAllByText('FEEDBACK.TAB_COUNT')[0]);
      expect(await screen.findByText('FEEDBACK.COUNT_DESCRIPTION')).toBeInTheDocument();
      expect(router.state.location.search).toBe('?tab=count');

      await userEvent.click(screen.getAllByText('FEEDBACK.TAB_SATISFACTION')[0]);
      expect(await screen.findByText('FEEDBACK.SATISFACTION_DESCRIPTION')).toBeInTheDocument();
    });
  });

});
