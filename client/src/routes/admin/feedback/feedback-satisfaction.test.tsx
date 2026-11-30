import { describe, expect, test } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { chooseFolder, clickConfirm, mockApis, renderTab } from './feedback-list-test-helpers';

describe('チャット満足度タブ', () => {
    test('満足度の一覧が表示されること', async () => {
      mockApis();
      await renderTab('satisfaction', '見積相談');

      expect(screen.getByText('★★★★☆')).toBeInTheDocument();
      expect(screen.getByText('営業アシスタント')).toBeInTheDocument();
      expect(screen.getByText('山田太郎')).toBeInTheDocument();
      expect(screen.getByText('2026/11/02 10:00')).toBeInTheDocument();
      expect(screen.getByText('ON')).toBeInTheDocument();
      expect(await screen.findByText('フォルダB')).toBeInTheDocument();
    });

    test('初期表示では更新日時の降順で 1 ページ目を 5 件取得すること', async () => {
      const log = mockApis();
      await renderTab('satisfaction', '見積相談');

      const params = log.satisfaction[0];
      expect(params.get('page')).toBe('0');
      expect(params.get('size')).toBe('5');
      expect(params.get('sortField')).toBe('updatedAt');
      expect(params.get('sortOrder')).toBe('desc');
      expect(params.has('rating')).toBe(false);
    });

    test('並べ替えの項目に、追加学習順・学習先フォルダ名順・チャット名順・アシスタント表示名順を出さないこと', async () => {
      mockApis();
      await renderTab('satisfaction', '見積相談');

      await userEvent.click(screen.getByTestId('feedback-sort-trigger'));
      const fieldOptions = await screen.findAllByTestId('feedback-sort-field-option');

      expect(fieldOptions.map((option) => option.textContent)).toEqual([
        'FEEDBACK.SORT_BY_UPDATED',
        'FEEDBACK.SORT_BY_LEVEL',
      ]);
    });

    test('満足度で絞り込むと rating を付けて取得し直すこと', async () => {
      const log = mockApis();
      await renderTab('satisfaction', '見積相談');

      await userEvent.click(screen.getByText('FEEDBACK.ALL_SATISFACTION'));
      await userEvent.click(await screen.findByRole('option', { name: '★★★☆☆' }));

      await waitFor(() =>
        expect(log.satisfaction.some((p) => p.get('rating') === 'GOOD')).toBe(true),
      );
    });

    test('追加学習すると roomId を送ること', async () => {
      const log = mockApis();
      await renderTab('satisfaction', '見積相談');

      await userEvent.click(screen.getByTestId('feedback-menu-rf1'));
      await userEvent.click(await screen.findByText('FEEDBACK.SPECIFY_FOLDER'));
      await chooseFolder('フォルダA');
      await clickConfirm();

      await waitFor(() => expect(log.learning).toHaveLength(1));
      expect(log.learning[0].indexId).toBe('folder-1');
      expect(log.learning[0].fields).toEqual({ roomId: 'room1' });
      expect(log.learning[0].fileName).toBe('追加学習_ルーム_room1.md');
      // ルームのやり取り（質問と回答）が学習データの本文に入ること
      expect(log.learning[0].text).toContain('## 質問\nQ-m1\n\n## 回答\nA-m1');
    });

    /** 追加学習の操作（メニュー → フォルダ指定 → 確定）をする */
    /**
     * 学習先ダイアログを開く。クラウドへ送れる回答なら、クラウドの学習先（フォルダA）へ変更して確定する
     * （送れない回答ではクラウドが候補に出ないため、開くだけにする）
     */
    async function submitLearning(cloudAllowed = true) {
      await userEvent.click(screen.getByTestId('feedback-menu-rf1'));
      await userEvent.click(await screen.findByText('FEEDBACK.SPECIFY_FOLDER'));
      if (!cloudAllowed) {
        await waitFor(() => expect(screen.queryByText('CHAT.LOADING')).not.toBeInTheDocument());
        return;
      }
      await chooseFolder('フォルダA');
      await clickConfirm();
    }

    test('編集で版が分かれたルームは、最新の版のやり取りだけを学習データにすること', async () => {
      // m1 を編集して m1b を作った。古い版 m1・m2 は学習させない
      const log = mockApis({
        messages: [
          { id: 'm1', parentId: null },
          { id: 'm2', parentId: 'm1' },
          { id: 'm1b', parentId: null },
          { id: 'm3', parentId: 'm1b' },
        ],
      });
      await renderTab('satisfaction', '見積相談');

      await submitLearning();

      await waitFor(() => expect(log.learning).toHaveLength(1));
      const { text } = log.learning[0];
      expect(text).toContain('Q-m1b');
      expect(text).toContain('Q-m3');
      expect(text).not.toContain('Q-m1\n');
      expect(text).not.toContain('Q-m2');
    });

    test('やり取りが 0 件のルームは、クラウドの学習先を選べず送らないこと（NAW-1462）', async () => {
      const log = mockApis({ messages: [] });
      await renderTab('satisfaction', '見積相談');

      await submitLearning(false);

      expect(screen.getByTestId('feedback-learning-confirm-button')).toBeDisabled();
      expect(log.learning).toHaveLength(0);
    });

    test('本文が ERROR のやり取りがあるルームは、クラウドの学習先を選べず送らないこと（NAW-1462）', async () => {
      const log = mockApis({
        contents: [
          {
            messageId: 'm1',
            status: 'ERROR',
            question: 'Q',
            answer: 'エラーの文',
          },
        ],
      });
      await renderTab('satisfaction', '見積相談');

      await submitLearning(false);

      await waitFor(() => expect(log.contentRequests).toHaveLength(1));
      expect(screen.getByTestId('feedback-learning-confirm-button')).toBeDisabled();
      expect(log.learning).toHaveLength(0);
    });

    test('学習しない過去の版にだけ本文の無い回答があるルームは、クラウドへ送れること（NAW-1462 BF-03）', async () => {
      const log = mockApis({
        messages: [
          { id: 'm1', parentId: null },
          { id: 'm1b', parentId: null },
        ],
        contents: [
          {
            messageId: 'm1b',
            status: 'OK',
            question: 'Q-m1b',
            answer: 'A-m1b',
          },
        ],
      });
      await renderTab('satisfaction', '見積相談');

      await submitLearning();

      await waitFor(() => expect(log.learning).toHaveLength(1));
      expect(log.learning[0].text).toContain('Q-m1b');
    });

    test('表示中の版に管理サーバーの本文が無い回答（セキュア）があるルームは、クラウドへ送らないこと（NAW-1462 BF-03）', async () => {
      const log = mockApis({
        messages: [
          { id: 'm1', parentId: null },
          { id: 'm2', parentId: 'm1' },
        ],
        contents: [{ messageId: 'm1', status: 'OK', question: 'Q-m1', answer: 'A-m1' }],
      });
      await renderTab('satisfaction', '見積相談');

      await submitLearning(false);

      await waitFor(() => expect(log.contentRequests).toHaveLength(1));
      expect(screen.getByTestId('feedback-learning-confirm-button')).toBeDisabled();
      expect(log.learning).toHaveLength(0);
    });
  });
