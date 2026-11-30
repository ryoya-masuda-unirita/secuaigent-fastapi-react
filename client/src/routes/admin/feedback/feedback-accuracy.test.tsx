import { describe, expect, test } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { FIXTURE_TENANT_ADMIN, renderApp, setAuthUser } from '@/test/render-app';
import { FIXTURE_ACCURACY, chooseFolder, clickConfirm, mockApis, mockCalls, renderTab } from './feedback-list-test-helpers';

describe('回答精度評価タブ', () => {
    test('評価の一覧が表示されること', async () => {
      mockApis();
      await renderTab('accuracy', '営業アシスタント');

      // HTML・Markdown の記号は取り除いて 1 行にする
      expect(screen.getByText('見積 の 出し方 は?')).toBeInTheDocument();
      expect(screen.getByText('手順を確認')).toBeInTheDocument();
      expect(screen.getByText('FEEDBACK.ACCURATE')).toBeInTheDocument();
      expect(screen.getByText('FEEDBACK.INACCURATE')).toBeInTheDocument();
      expect(screen.getByText('2026/11/01 09:05')).toBeInTheDocument();
      expect(screen.getByText('ON')).toBeInTheDocument();
      expect(screen.getByText('OFF')).toBeInTheDocument();
      expect(await screen.findByText('フォルダA')).toBeInTheDocument();
      expect(screen.getByText('FEEDBACK.PAGE_COUNT')).toBeInTheDocument();
    });

    test('アシスタント名がないときは不明なアシスタントと表示すること', async () => {
      mockApis();
      await renderTab('accuracy', '営業アシスタント');

      expect(screen.getByText('CHAT.MESSAGE.UNKNOWN_ASSISTANT')).toBeInTheDocument();
    });

    test('0 件のときはデータなしと表示すること', async () => {
      setAuthUser(FIXTURE_TENANT_ADMIN);
      renderApp('/admin/feedback?tab=accuracy');

      expect(await screen.findByText('FEEDBACK.NO_DATA')).toBeInTheDocument();
    });

    test('初期表示では更新日時の降順で 1 ページ目を 5 件取得すること', async () => {
      const log = mockApis();
      await renderTab('accuracy', '営業アシスタント');

      const params = log.accuracy[0];
      expect(params.get('page')).toBe('0');
      expect(params.get('size')).toBe('5');
      expect(params.get('sortField')).toBe('updatedAt');
      expect(params.get('sortOrder')).toBe('desc');
      expect(params.has('rating')).toBe(false);
      expect(params.has('assistantId')).toBe(false);
      expect(params.has('folderId')).toBe(false);
    });

    test('精度で絞り込むと rating を付けて取得し直すこと', async () => {
      const log = mockApis();
      await renderTab('accuracy', '営業アシスタント');

      await userEvent.click(screen.getByText('FEEDBACK.ALL_ACCURACY'));
      await userEvent.click(await screen.findByRole('option', { name: 'FEEDBACK.INACCURATE' }));

      await waitFor(() => expect(log.accuracy.some((p) => p.get('rating') === 'BAD')).toBe(true));
    });

    test('アシスタントで絞り込むと assistantId を付けて取得し直すこと', async () => {
      const log = mockApis();
      await renderTab('accuracy', '営業アシスタント');

      await userEvent.click(screen.getByTestId('feedback-assistant-trigger'));
      const options = await screen.findAllByTestId('feedback-assistant-option');
      await userEvent.click(
        options.find((option) => option.textContent?.includes('営業アシスタント'))!,
      );

      await waitFor(() =>
        expect(log.accuracy.some((p) => p.get('assistantId') === 'a1')).toBe(true),
      );
    });

    test('並べ替えの項目を変えると sortField を変えて取得し直すこと', async () => {
      const log = mockApis();
      await renderTab('accuracy', '営業アシスタント');

      await userEvent.click(screen.getByTestId('feedback-sort-trigger'));
      const fieldOptions = await screen.findAllByTestId('feedback-sort-field-option');
      await userEvent.click(fieldOptions[1]);

      await waitFor(() =>
        expect(log.accuracy.some((p) => p.get('sortField') === 'accuracy')).toBe(true),
      );
    });

    test('並べ替えの項目に、追加学習順・学習先フォルダ名順・アシスタント表示名順を出さないこと', async () => {
      mockApis();
      await renderTab('accuracy', '営業アシスタント');

      await userEvent.click(screen.getByTestId('feedback-sort-trigger'));
      const fieldOptions = await screen.findAllByTestId('feedback-sort-field-option');

      expect(fieldOptions.map((option) => option.textContent)).toEqual([
        'FEEDBACK.SORT_BY_UPDATED',
        'FEEDBACK.SORT_BY_ACCURACY',
      ]);
    });

    test('別の学習先フォルダを選んで変更すると feedbackId を送り、旧データを消してダイアログを閉じること', async () => {
      const log = mockApis();
      await renderTab('accuracy', '営業アシスタント');

      await userEvent.click(screen.getByTestId('feedback-menu-fb1'));
      await userEvent.click(await screen.findByText('FEEDBACK.SPECIFY_FOLDER'));
      await chooseFolder('フォルダB');

      await clickConfirm();

      await waitFor(() => expect(log.learning).toHaveLength(1));
      expect(log.learning[0].indexId).toBe('folder-2');
      // 追加を確かめてから旧データを削除する
      await waitFor(() => expect(log.deleted).toEqual(['folder-1/old-fb1']));
      expect(log.learning[0].fields).toEqual({ feedbackId: 'fb1' });
      expect(log.learning[0].fileName).toBe('追加学習_fb1.md');
      await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
      // 登録後は一覧を読み直す
      await waitFor(() => expect(mockCalls(log.accuracy)).toBeGreaterThanOrEqual(2));
    });

    test('学習先フォルダが未選択の行では追加学習を押せないこと', async () => {
      mockApis();
      await renderTab('accuracy', '営業アシスタント');

      await userEvent.click(screen.getByTestId('feedback-menu-fb2'));
      await userEvent.click(await screen.findByText('FEEDBACK.SPECIFY_FOLDER'));

      expect(await screen.findByTestId('feedback-learning-confirm-button')).toBeDisabled();
    });

    test('クラウドの学習先へは、管理サーバーから取り直した原文を送ること（NAW-1462）', async () => {
      const log = mockApis();
      await renderTab('accuracy', '営業アシスタント');

      await userEvent.click(screen.getByTestId('feedback-menu-fb1'));
      await userEvent.click(await screen.findByText('FEEDBACK.SPECIFY_FOLDER'));
      await chooseFolder('フォルダB');
      const confirm = await screen.findByTestId('feedback-learning-confirm-button');
      await waitFor(() => expect(confirm).toBeEnabled());
      await userEvent.click(confirm);

      await waitFor(() => expect(log.learning).toHaveLength(1));
      expect(log.learning[0].text).toContain('Q-m1');
      expect(log.learning[0].text).toContain('A-m1');
      // 候補の確認と確定時の再確認で、選んだ行の ID だけを照会する
      expect(log.contentRequests).toEqual([['m1'], ['m1']]);
    });

    test('一覧に本文の無い評価（セキュア）は、本文を照会せずクラウドの学習先を出さないこと（NAW-1462 BF-02）', async () => {
      const secureRow = {
        ...FIXTURE_ACCURACY.feedbacks.content[0],
        message: {
          ...FIXTURE_ACCURACY.feedbacks.content[0].message,
          content: { question: null, answer: null },
        },
      };
      const log = mockApis({
        accuracy: {
          ...FIXTURE_ACCURACY,
          feedbacks: { ...FIXTURE_ACCURACY.feedbacks, content: [secureRow] },
        } as unknown as typeof FIXTURE_ACCURACY,
      });
      await renderTab('accuracy', '営業アシスタント');

      await userEvent.click(screen.getByTestId('feedback-menu-fb1'));
      await userEvent.click(await screen.findByText('FEEDBACK.SPECIFY_FOLDER'));

      expect(await screen.findByTestId('feedback-learning-confirm-button')).toBeDisabled();
      expect(log.contentRequests).toHaveLength(0);
      expect(log.learning).toHaveLength(0);
    });

    test('管理サーバーに同じ ID の原文が無い評価は、クラウドの学習先を出さないこと（NAW-1462 BF-02）', async () => {
      const log = mockApis({ contents: [] });
      await renderTab('accuracy', '営業アシスタント');

      await userEvent.click(screen.getByTestId('feedback-menu-fb1'));
      await userEvent.click(await screen.findByText('FEEDBACK.SPECIFY_FOLDER'));

      await waitFor(() => expect(log.contentRequests).toEqual([['m1']]));
      expect(screen.getByTestId('feedback-learning-confirm-button')).toBeDisabled();
      expect(log.learning).toHaveLength(0);
    });

    test('追加学習に失敗したらダイアログを開いたままにすること', async () => {
      const log = mockApis({ learningFails: true });
      await renderTab('accuracy', '営業アシスタント');

      await userEvent.click(screen.getByTestId('feedback-menu-fb1'));
      await userEvent.click(await screen.findByText('FEEDBACK.SPECIFY_FOLDER'));
      await chooseFolder('フォルダB');
      await clickConfirm();

      await waitFor(() => expect(screen.getByTestId('feedback-learning-confirm-button')).toBeEnabled());
      expect(screen.getByRole('dialog')).toBeInTheDocument();
      expect(log.learning).toHaveLength(0);
    });
  });
