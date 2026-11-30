import { describe, expect, test } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { API_PATHS } from '@/lib/constants/api-paths';
import { mockPath } from '@/mocks/utils';
import { server } from '@/test/setup';
import { FIXTURE_TENANT_ADMIN, renderApp, setAuthUser } from '@/test/render-app';
import { useToastStore } from '@/components/shared/toast-store';
import { INDEX_ID, FIXTURE_LOCAL_INDEX, FIXTURE_FILES, LOCAL_FILE_DELETION_PATH, DELETION_REFLECTION_PATH, mockApis, renderPage, openFileMenu } from './training-data-detail-test-helpers';

describe('TrainingDataDetailPage ローカル', () => {
  describe('ローカルのフォルダ', () => {
    test('一覧はクラウドではなくローカル用サーバーから、API キーを付けて取ること', async () => {
      const log = mockApis({ index: FIXTURE_LOCAL_INDEX });
      await renderPage();

      expect(log.localRequests).toEqual([
        {
          method: 'GET',
          path: `/api/admin/indexes/${INDEX_ID}/files`,
          authKey: 'mock-local-key',
        },
      ]);
      expect(log.cloudFileRequests).toEqual([]);
    });

    test('削除はクラウドではなくローカル用サーバーへ送られること', async () => {
      const log = mockApis({ index: FIXTURE_LOCAL_INDEX });
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openFileMenu(user, 1);
      await user.click(await screen.findByTestId('training-data-file-menu-delete'));
      await user.click(await screen.findByTestId('training-data-delete-confirm'));

      await waitFor(() =>
        expect(log.localRequests).toContainEqual({
          method: 'DELETE',
          path: `/api/admin/indexes/${INDEX_ID}/files/f2/deletion`,
          authKey: 'mock-local-key',
        }),
      );
      expect(log.cloudFileRequests).toEqual([]);
      // ローカルで削除したら、クラウドの一覧へ削除を記録する（NAW-1415）
      await waitFor(() => expect(log.reflectedDeletions).toEqual(['f2']));
      expect(screen.queryByTestId('training-data-retry-deletion-reflection')).not.toBeInTheDocument();
    });

    test('一覧への反映に失敗すると再試行ボタンが出て、押すと反映だけを再試行すること', async () => {
      /** ローカルで削除済みで一覧への記録だけ失敗したら、ボタンで削除を送り直さずに記録し直す（NAW-1415） */
      const log = mockApis({ index: FIXTURE_LOCAL_INDEX });
      server.use(
        http.delete(DELETION_REFLECTION_PATH, () => HttpResponse.json({}, { status: 500 }), {
          once: true,
        }),
      );
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openFileMenu(user, 1);
      await user.click(await screen.findByTestId('training-data-file-menu-delete'));
      await user.click(await screen.findByTestId('training-data-delete-confirm'));

      const retry = await screen.findByTestId('training-data-retry-deletion-reflection');
      expect(retry).toHaveTextContent('LEARNING_DATA.FEEDBACK_LEARNING_RETRY_DELETE_REFLECTION');
      await waitFor(() => expect(retry).toBeEnabled());
      log.localRequests.length = 0;

      await user.click(retry);

      await waitFor(() => expect(log.reflectedDeletions).toEqual(['f2']));
      await waitFor(() =>
        expect(
          screen.queryByTestId('training-data-retry-deletion-reflection'),
        ).not.toBeInTheDocument(),
      );
      expect(log.localRequests.filter((r) => r.method === 'DELETE')).toEqual([]);
    });

    test('削除の結果が分からないファイルは、再試行で削除結果を照会してから反映すること', async () => {
      /** 削除の応答が失敗した記録は、再試行で deletion-status を照会し、削除済みなら一覧へ反映する */
      const log = mockApis({ index: FIXTURE_LOCAL_INDEX });
      server.use(
        http.delete(LOCAL_FILE_DELETION_PATH, () => HttpResponse.json({}, { status: 500 }), {
          once: true,
        }),
      );
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openFileMenu(user, 1);
      await user.click(await screen.findByTestId('training-data-file-menu-delete'));
      await user.click(await screen.findByTestId('training-data-delete-confirm'));

      const retry = await screen.findByTestId('training-data-retry-deletion-reflection');
      await waitFor(() => expect(retry).toBeEnabled());
      await user.click(retry);

      await waitFor(() => expect(log.reflectedDeletions).toEqual(['f2']));
      expect(log.localRequests).toContainEqual({
        method: 'GET',
        path: `/api/admin/indexes/${INDEX_ID}/files/f2/deletion-status`,
        authKey: 'mock-local-key',
      });
    });

    test('更新者名は、表示しているファイルのログイン ID だけでユーザーを引いて出すこと', async () => {
      const loginIdQueries: string[][] = [];
      server.use(
        http.get(mockPath(API_PATHS.ADMIN.USERS.LIST), ({ request }) => {
          loginIdQueries.push(new URL(request.url).searchParams.getAll('loginIds'));
          return HttpResponse.json({
            content: [
              { id: 'uuid-1', loginId: 'yamada', name: '山田太郎', role: 'USER', loginKey: null, isRequiredPasswordReset: false, totalCredits: 0 },
            ],
            totalElements: 1,
            totalPages: 1,
            page: 0,
            size: 10,
          });
        }),
      );
      mockApis({
        index: FIXTURE_LOCAL_INDEX,
        files: FIXTURE_FILES.map((file) => ({ ...file, userId: 'yamada', updatedBy: 'yamada' })),
      });
      await renderPage();

      await waitFor(() => expect(screen.getAllByText('山田太郎').length).toBeGreaterThan(0));
      expect(loginIdQueries).toContainEqual(['yamada']);
    });

    test('ログイン ID でユーザーを引けないときは、ID を出さず削除されたユーザーと出すこと', async () => {
      server.use(
        http.get(mockPath(API_PATHS.ADMIN.USERS.LIST), () =>
          HttpResponse.json({ content: [], totalElements: 0, totalPages: 1, page: 0, size: 10 }),
        ),
      );
      mockApis({
        index: FIXTURE_LOCAL_INDEX,
        files: FIXTURE_FILES.map((file) => ({ ...file, userId: 'retired', updatedBy: 'retired' })),
      });
      await renderPage();

      await waitFor(() =>
        expect(screen.getAllByTestId('training-data-file-updated-by')[0]).toHaveTextContent(
          'LEARNING_DATA.UPDATED_BY_DELETED',
        ),
      );
      expect(screen.queryByText('retired')).not.toBeInTheDocument();
    });

    test('名前を引く前の行を出さず、実在のユーザーが削除されたユーザーと出る瞬間が無いこと', async () => {
      let releaseUsers: () => void = () => undefined;
      const usersGate = new Promise<void>((resolve) => {
        releaseUsers = resolve;
      });
      server.use(
        http.get(mockPath(API_PATHS.ADMIN.USERS.LIST), async () => {
          await usersGate;
          return HttpResponse.json({
            content: [
              { id: 'uuid-1', loginId: 'yamada', name: '山田太郎', role: 'USER', loginKey: null, isRequiredPasswordReset: false, totalCredits: 0 },
            ],
            totalElements: 1,
            totalPages: 1,
            page: 0,
            size: 10,
          });
        }),
      );
      mockApis({
        index: FIXTURE_LOCAL_INDEX,
        files: FIXTURE_FILES.map((file) => ({ ...file, userId: 'yamada', updatedBy: 'yamada' })),
      });
      setAuthUser(FIXTURE_TENANT_ADMIN);
      renderApp(`/admin/training-data/${INDEX_ID}`);

      // ユーザーの応答が返るまで、一覧の行も「削除されたユーザー」も出さない
      await waitFor(() => expect(document.querySelector('[data-testid="training-data-detail-title"]')).not.toBeNull());
      await new Promise((resolve) => setTimeout(resolve, 300));
      expect(screen.queryAllByTestId('training-data-file-updated-by')).toHaveLength(0);
      expect(screen.queryByText('LEARNING_DATA.UPDATED_BY_DELETED')).not.toBeInTheDocument();

      releaseUsers();
      await waitFor(() => expect(screen.getAllByText('山田太郎').length).toBeGreaterThan(0));
    });

    test('名前を引けなかったときは、全行を削除されたユーザーと出さず、一覧の取得の失敗として扱うこと', async () => {
      server.use(
        http.get(mockPath(API_PATHS.ADMIN.USERS.LIST), () =>
          HttpResponse.json({ message: 'ng' }, { status: 500 }),
        ),
      );
      mockApis({
        index: FIXTURE_LOCAL_INDEX,
        files: FIXTURE_FILES.map((file) => ({ ...file, userId: 'yamada', updatedBy: 'yamada' })),
      });
      setAuthUser(FIXTURE_TENANT_ADMIN);
      renderApp(`/admin/training-data/${INDEX_ID}`);

      await waitFor(() => expect(screen.queryByTestId('training-data-detail-title')).not.toBeNull());
      await new Promise((resolve) => setTimeout(resolve, 500));
      expect(screen.queryAllByTestId('training-data-file-updated-by')).toHaveLength(0);
      expect(screen.queryByText('LEARNING_DATA.UPDATED_BY_DELETED')).not.toBeInTheDocument();
    });

    async function openEditWithReplacement(user: ReturnType<typeof userEvent.setup>) {
      await openFileMenu(user, 0);
      await user.click(await screen.findByTestId('training-data-file-edit-settings'));
      await user.upload(
        await screen.findByTestId('training-data-edit-file-input'),
        new File(['差し替え後'], 'replacement.pdf', { type: 'application/pdf' }),
      );
    }

    async function chooseChunkOption(user: ReturnType<typeof userEvent.setup>, label: string) {
      const dialog = screen.getByTestId('training-data-edit-reference').closest('[role="dialog"]') as HTMLElement;
      await user.click(within(dialog).getByRole('combobox'));
      await user.click(await within(dialog).findByText(label));
    }

    async function enterChunkNumber(user: ReturnType<typeof userEvent.setup>, value: string) {
      await chooseChunkOption(user, '数値を指定');
      const input = screen.getByPlaceholderText('数値を入力');
      await user.clear(input);
      await user.type(input, value);
      await user.click(screen.getByRole('button', { name: 'COMMON.CONFIRM_SELECTION' }));
    }

    test('ファイルを差し替えると、分割長を変えていなくてもフォームの分割長を送ること', async () => {
      /** 一覧に分割長が無いローカルファイルの差し替えでは、フォームの既定値（中 = 1000）を送る（NAW-1478） */
      const log = mockApis({ index: FIXTURE_LOCAL_INDEX });
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openEditWithReplacement(user);
      expect(screen.getByTestId('training-data-edit-chunk-size-hint')).toBeInTheDocument();
      await user.click(screen.getByTestId('training-data-edit-submit'));

      await waitFor(() => expect(log.localSplitLengths).toEqual(['1000']));
      expect(log.cloudFileRequests).toEqual([]);
    });

    test('ファイルを差し替えるときに分割長を変えると、変えた値を送ること', async () => {
      /** 利用者が選んだ分割長（大 = 2000）を送る（NAW-1478） */
      const log = mockApis({ index: FIXTURE_LOCAL_INDEX });
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openEditWithReplacement(user);
      await chooseChunkOption(user, '大');
      await user.click(screen.getByTestId('training-data-edit-submit'));

      await waitFor(() => expect(log.localSplitLengths).toEqual(['2000']));
    });

    test('差し替えで分割長が範囲外なら保存せずにエラーを出し、直すと保存できること', async () => {
      /** 99 は 100〜10,000 の範囲外のため送らず、入力欄で知らせる。100 に直すと送る（NAW-1478） */
      const log = mockApis({ index: FIXTURE_LOCAL_INDEX });
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openEditWithReplacement(user);
      await enterChunkNumber(user, '99');
      await user.click(screen.getByTestId('training-data-edit-submit'));

      expect(await screen.findByTestId('training-data-edit-chunk-size-error')).toHaveTextContent(
        'LEARNING_DATA.EDIT_DATA_INVALID_SPLIT_LENGTH',
      );
      expect(log.localSplitLengths).toEqual([]);

      await enterChunkNumber(user, '100');
      expect(screen.queryByTestId('training-data-edit-chunk-size-error')).not.toBeInTheDocument();
      await user.click(screen.getByTestId('training-data-edit-submit'));

      await waitFor(() => expect(log.localSplitLengths).toEqual(['100']));
    });

    test('ファイルを差し替えずに名前だけ変えると、分割長を送らないこと', async () => {
      /** 差し替えでなければ、これまでどおり変えていない分割長は送らない */
      const log = mockApis({ index: FIXTURE_LOCAL_INDEX });
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openFileMenu(user, 0);
      await user.click(await screen.findByTestId('training-data-file-edit-settings'));
      expect(screen.queryByTestId('training-data-edit-chunk-size-hint')).not.toBeInTheDocument();
      await user.type(screen.getByTestId('training-data-edit-display-name'), '改');
      await user.click(screen.getByTestId('training-data-edit-submit'));

      await waitFor(() => expect(log.localSplitLengths).toEqual([null]));
    });

    test('既存ファイルの編集では、差し替えるまで分割長を変更できず不明と表示すること', async () => {
      /** ローカル用サーバーは分割長を返さないため、現在値は不明と出す（NAW-1476 BF-01） */
      mockApis({ index: FIXTURE_LOCAL_INDEX });
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openFileMenu(user, 0);
      await user.click(await screen.findByTestId('training-data-file-edit-settings'));
      const dialog = (await screen.findByTestId('training-data-edit-reference')).closest(
        '[role="dialog"]',
      ) as HTMLElement;
      expect(within(dialog).queryByRole('combobox')).not.toBeInTheDocument();
      expect(screen.getByTestId('training-data-edit-chunk-size-readonly')).toHaveTextContent(
        'LEARNING_DATA.EDIT_DATA_CHUNK_SIZE_UNKNOWN',
      );
      expect(screen.getByText('LEARNING_DATA.EDIT_DATA_CHUNK_SIZE_REPLACEMENT_ONLY')).toBeInTheDocument();
    });

    test('差し替えを取り消すか空のファイルに選び直すと参照表示に戻り、選び直すと分割長が初期値に戻ること', async () => {
      /** 差し替え用に選んだ分割長は、差し替えをやめたら捨てる。別の差し替えファイルへの選び直しでは残す（NAW-1476 BF-02） */
      const log = mockApis({ index: FIXTURE_LOCAL_INDEX });
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });
      const fileInput = () => screen.getByTestId('training-data-edit-file-input');
      const replacement = new File(['差し替え後'], 'replacement.pdf', { type: 'application/pdf' });

      await openEditWithReplacement(user);
      expect(screen.queryByTestId('training-data-edit-chunk-size-readonly')).not.toBeInTheDocument();
      await chooseChunkOption(user, '大');
      await user.upload(fileInput(), new File(['別の差し替え'], 'another.pdf', { type: 'application/pdf' }));
      expect(within(screen.getByRole('dialog')).getByRole('combobox')).toHaveTextContent('大');

      await user.click(within(screen.getByTestId('training-data-edit-file-chip')).getByRole('button'));
      expect(screen.getByTestId('training-data-edit-chunk-size-readonly')).toBeInTheDocument();
      await user.upload(fileInput(), replacement);
      expect(within(screen.getByRole('dialog')).getByRole('combobox')).toHaveTextContent('中');

      await chooseChunkOption(user, '大');
      await user.upload(fileInput(), new File([], 'empty.pdf', { type: 'application/pdf' }));
      expect(screen.getByTestId('training-data-edit-chunk-size-readonly')).toBeInTheDocument();
      await user.upload(fileInput(), replacement);
      expect(within(screen.getByRole('dialog')).getByRole('combobox')).toHaveTextContent('中');

      await user.click(within(screen.getByTestId('training-data-edit-file-chip')).getByRole('button'));
      await user.click(screen.getByTestId('training-data-edit-submit'));
      await waitFor(() => expect(log.localSplitLengths).toEqual([null]));
    });

    test('空のファイルを選んで保存すると、分割長を送らず表示名とリンクを送ること', async () => {
      /** 0 バイトは差し替えにならないため、分割長を送らない（NAW-1476 BF-03） */
      const log = mockApis({ index: FIXTURE_LOCAL_INDEX });
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openEditWithReplacement(user);
      await chooseChunkOption(user, '大');
      await user.upload(
        screen.getByTestId('training-data-edit-file-input'),
        new File([], 'empty.pdf', { type: 'application/pdf' }),
      );
      await user.type(screen.getByTestId('training-data-edit-display-name'), '改');
      await user.click(screen.getByTestId('training-data-edit-submit'));

      await waitFor(() => expect(log.localSplitLengths).toEqual([null]));
      expect(log.cloudFileRequests).toEqual([]);
    });

    test('接続先が登録されていないときは、どこにも送らずエラーを表示すること', async () => {
      const log = mockApis({ index: { ...FIXTURE_LOCAL_INDEX, tenantEndpoints: [] } });
      useToastStore.getState().clear();
      setAuthUser(FIXTURE_TENANT_ADMIN);
      renderApp(`/admin/training-data/${INDEX_ID}`);

      await waitFor(() => expect(useToastStore.getState().toasts).toHaveLength(1));
      expect(useToastStore.getState().toasts[0].type).toBe('error');
      expect(log.localRequests).toEqual([]);
      expect(log.cloudFileRequests).toEqual([]);
    });
  });

});
