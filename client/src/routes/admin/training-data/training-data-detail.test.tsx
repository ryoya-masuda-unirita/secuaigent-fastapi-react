import { describe, expect, test, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { API_PATHS } from '@/lib/constants/api-paths';
import { mockPath } from '@/mocks/utils';
import { server } from '@/test/setup';
import { FIXTURE_TENANT_ADMIN, renderApp, setAuthUser } from '@/test/render-app';
import { LEARNING_FOLDERS_QUERY_KEY } from '@/hooks/use-training-data';
import { INDEX_ID, FIXTURE_LOCAL_INDEX, FIXTURE_FILES, DETAIL_PATH, mockApis, renderPage, openFileMenu } from './training-data-detail-test-helpers';

describe('TrainingDataDetailPage', () => {
  describe('表示', () => {
    test('フォルダ名が見出しに、ファイルが一覧に表示されること', async () => {
      mockApis();
      await renderPage();

      expect(screen.getByTestId('training-data-detail-title')).toHaveTextContent('製品マニュアル');
      const rows = screen.getAllByTestId('training-data-file-row');
      expect(rows).toHaveLength(2);
      // 表示名の無いファイルはファイル名を表示名にし、更新者は API が返す名前にする
      expect(within(rows[0]).getByText('manual-link')).toBeInTheDocument();
      expect(within(rows[0]).getByText('山田太郎')).toBeInTheDocument();
      // 学習設定（ON / OFF）の列は出さない（NAW-1405）
      expect(screen.queryByText('LEARNING_DATA.STATUS_ON')).not.toBeInTheDocument();
      expect(screen.queryByText('LEARNING_DATA.STATUS_OFF')).not.toBeInTheDocument();
      expect(within(rows[1]).getByText('rules.txt')).toBeInTheDocument();
      expect(screen.getByText('1-2件 / 2件')).toBeInTheDocument();
    });

    test('初期の取得条件が page 0・size 10・更新日時の降順であること', async () => {
      const log = mockApis();
      await renderPage();

      const params = log.fileListParams[0];
      expect(params.get('page')).toBe('0');
      expect(params.get('size')).toBe('10');
      expect(params.get('sort')).toBe('updatedAt,desc');
      expect(params.has('displayName')).toBe(false);
    });

    test('クラウド接続ではダウンロードができ、一括同期と案内は出ないこと', async () => {
      mockApis();
      await renderPage();

      expect(screen.getAllByTestId('training-data-file-download-button')).toHaveLength(2);
      expect(screen.queryByTestId('training-data-sync-button')).not.toBeInTheDocument();
      expect(screen.queryByText('LEARNING_DATA.LOCAL_INFO_TITLE')).not.toBeInTheDocument();
    });

    test('ローカル接続では案内と一括同期が出て、ダウンロードは出ないこと', async () => {
      mockApis({ index: FIXTURE_LOCAL_INDEX });
      await renderPage();

      expect(screen.getByText('LEARNING_DATA.LOCAL_INFO_TITLE')).toBeInTheDocument();
      expect(screen.getByTestId('training-data-sync-button')).toBeInTheDocument();
      expect(screen.queryByTestId('training-data-file-download-button')).not.toBeInTheDocument();
    });

    test('詳細を取得できないとき、データがありませんと表示されること', async () => {
      mockApis({ detailFails: true });
      setAuthUser(FIXTURE_TENANT_ADMIN);
      renderApp(`/admin/training-data/${INDEX_ID}`);

      expect(await screen.findByText('COMMON.NO_DATA')).toBeInTheDocument();
      expect(screen.getByTestId('training-data-detail-title')).toHaveTextContent('LEARNING_DATA.DETAIL_TITLE');
    });
  });

  describe('検索と絞り込み', () => {
    test('検索語が表示名とファイル名の条件で送られること', async () => {
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await user.type(screen.getByTestId('training-data-file-search-input'), 'abc');

      await waitFor(() => {
        const params = log.fileListParams[log.fileListParams.length - 1];
        expect(params.get('displayName')).toBe('abc');
        expect(params.get('fileName')).toBe('abc');
      });
    });

    test('学習設定の絞り込みがなく、一覧の取得で status を送らないこと', async () => {
      const log = mockApis();
      await renderPage();

      expect(screen.queryByText('LEARNING_DATA.ALL_SETTINGS')).not.toBeInTheDocument();
      expect(log.fileListParams.every((params) => !params.has('status'))).toBe(true);
    });
  });

  describe('学習設定', () => {
    test('行のメニューに学習設定の ON・OFF の切り替えが出ないこと', async () => {
      mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openFileMenu(user, 0);

      expect(await screen.findByTestId('training-data-file-edit-settings')).toBeInTheDocument();
      expect(screen.queryByTestId('training-data-file-toggle-learning')).not.toBeInTheDocument();
    });
  });

  describe('削除', () => {
    test('行のメニューから削除を確認して実行できること', async () => {
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openFileMenu(user, 1);
      await user.click(await screen.findByTestId('training-data-file-menu-delete'));
      expect(await screen.findByText('LEARNING_DATA.DELETE_CONFIRM_MESSAGE')).toBeInTheDocument();
      await user.click(screen.getByTestId('training-data-delete-confirm'));

      await waitFor(() => expect(log.deletedFiles).toEqual(['f2']));
    });

    test('削除の確認でキャンセルすると削除されないこと', async () => {
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openFileMenu(user, 1);
      await user.click(await screen.findByTestId('training-data-file-menu-delete'));
      await user.click(await screen.findByTestId('training-data-delete-cancel'));

      expect(log.deletedFiles).toEqual([]);
      expect(screen.queryByText('LEARNING_DATA.DELETE_CONFIRM_MESSAGE')).not.toBeInTheDocument();
    });

    test('選択した複数のファイルをまとめて削除でき、選択が解除されること', async () => {
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await user.click(screen.getByText('rules.txt'));
      await user.click(screen.getByText('manual-link'));
      await user.click(screen.getByTestId('training-data-delete-selected-button'));
      await user.click(await screen.findByTestId('training-data-delete-confirm'));

      await waitFor(() => expect(log.deletedFiles.sort()).toEqual(['f1', 'f2']));
      expect(screen.getByTestId('training-data-add-button')).toBeInTheDocument();
    });
  });

  describe('名前の変更', () => {
    test('選択したファイルの表示名とリンク名を一覧上で変更できること', async () => {
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await user.click(screen.getByText('manual-link'));
      await user.click(screen.getByTestId('training-data-edit-name-button'));
      const displayName = screen.getByLabelText('学習データの表示名');
      await user.clear(displayName);
      await user.type(displayName, '新しい名前');
      await user.click(screen.getByTestId('training-data-save-rename-button'));

      await waitFor(() => expect(log.patchedFiles).toHaveLength(1));
      expect(log.patchedFiles[0].params.get('displayName')).toBe('新しい名前');
      // リンク名は変えていないので送らない
      expect(log.patchedFiles[0].params.has('reference')).toBe(false);
      expect(screen.getByText('新しい名前')).toBeInTheDocument();
    });
  });

  describe('学習データの追加', () => {
    async function openAddDialog(user: ReturnType<typeof userEvent.setup>) {
      await user.click(screen.getByTestId('training-data-add-button'));
      await screen.findByRole('dialog');
    }

    test('ファイルを選ぶと拡張子を除いた名前が表示名・リンク名に入り、まとめて追加できること', async () => {
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openAddDialog(user);
      const input = document.getElementById('file-upload') as HTMLInputElement;
      await user.upload(input, new File(['a'], 'guide.pdf', { type: 'application/pdf' }));

      expect(await screen.findByTestId('training-data-add-display-name')).toHaveValue('guide');
      expect(screen.getByTestId('training-data-add-reference')).toHaveValue('guide');

      await user.type(screen.getByTestId('training-data-add-link-prefix'), 'https://x/');
      await user.click(screen.getByTestId('training-data-add-apply-prefix'));
      expect(screen.getByTestId('training-data-add-reference')).toHaveValue('https://x/guide');
      // 押し直しても同じ接頭辞が重ならない
      await user.click(screen.getByTestId('training-data-add-apply-prefix'));
      expect(screen.getByTestId('training-data-add-reference')).toHaveValue('https://x/guide');

      await user.click(screen.getByTestId('training-data-add-submit'));

      await waitFor(() => expect(log.uploaded).toHaveLength(1));
      expect(log.uploaded[0].params.get('displayName')).toBe('guide');
      expect(log.uploaded[0].params.get('reference')).toBe('https://x/guide');
      expect(log.uploaded[0].params.get('splitLength')).toBe('1000');
      // backend はファイルを付けるとき name を必須にしている
      expect(log.uploaded[0].params.get('name')).toBe('guide.pdf');
      await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    });

    test('先頭に一括追加は、編集したリンクに付き、入力し直した文字を使うこと', async () => {
      mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openAddDialog(user);
      const input = document.getElementById('file-upload') as HTMLInputElement;
      await user.upload(input, new File(['a'], 'guide.pdf', { type: 'application/pdf' }));
      const reference = await screen.findByTestId('training-data-add-reference');
      await user.clear(reference);
      await user.type(reference, 'edited');

      const prefix = screen.getByTestId('training-data-add-link-prefix');
      await user.type(prefix, 'A/');
      await user.click(screen.getByTestId('training-data-add-apply-prefix'));
      expect(reference).toHaveValue('A/edited');

      // 文字を変えて押し直すと、変えた文字が使われる（最初に適用した文字が使われ続けない）
      await user.clear(prefix);
      await user.type(prefix, 'B/');
      await user.click(screen.getByTestId('training-data-add-apply-prefix'));
      expect(reference).toHaveValue('B/A/edited');
    });

    test('表示名を空にすると完了を押せず、送信されないこと', async () => {
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openAddDialog(user);
      const input = document.getElementById('file-upload') as HTMLInputElement;
      await user.upload(input, new File(['a'], 'guide.pdf'));
      await user.clear(await screen.findByTestId('training-data-add-display-name'));

      expect(screen.getByTestId('training-data-add-submit')).toBeDisabled();
      expect(log.uploaded).toEqual([]);
    });

    test('ファイルを選ぶまで完了を押せないこと', async () => {
      mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openAddDialog(user);

      expect(screen.getByTestId('training-data-add-submit')).toBeDisabled();
    });
  });

  describe('学習データの設定の編集', () => {
    test('表示名・リンク名を変更して保存でき、学習設定のスイッチは出ず status は送らないこと', async () => {
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openFileMenu(user, 0);
      await user.click(await screen.findByTestId('training-data-file-edit-settings'));
      const displayName = await screen.findByTestId('training-data-edit-display-name');
      expect(displayName).toHaveValue('製品マニュアル');
      expect(screen.getByTestId('training-data-edit-reference')).toHaveValue('manual-link');
      await user.clear(displayName);
      await user.type(displayName, '改訂版');
      await user.click(screen.getByTestId('training-data-edit-submit'));

      await waitFor(() => expect(log.patchedFiles).toHaveLength(1));
      const patch = log.patchedFiles[0];
      expect(patch.fileId).toBe('f1');
      expect(patch.params.get('displayName')).toBe('改訂版');
      expect(patch.params.has('status')).toBe(false);
      expect(screen.queryByTestId('training-data-edit-status')).not.toBeInTheDocument();
      // チャンク分割を変えていないので送らない。ファイルも選んでいない
      expect(patch.params.has('splitLength')).toBe(false);
      expect(patch.hasFile).toBe(false);
    });

    test('クラウドのファイル差し替えでは、変えていない分割長を送らないこと', async () => {
      /** 分割長を必ず送るのはローカルの差し替えだけ（NAW-1478） */
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openFileMenu(user, 0);
      await user.click(await screen.findByTestId('training-data-file-edit-settings'));
      await user.upload(
        await screen.findByTestId('training-data-edit-file-input'),
        new File(['b'], 'new.pdf', { type: 'application/pdf' }),
      );
      expect(screen.queryByTestId('training-data-edit-chunk-size-hint')).not.toBeInTheDocument();
      await user.click(screen.getByTestId('training-data-edit-submit'));

      await waitFor(() => expect(log.patchedFiles).toHaveLength(1));
      expect(log.patchedFiles[0].hasFile).toBe(true);
      expect(log.patchedFiles[0].params.has('splitLength')).toBe(false);
    });

    test('クラウドの既存ファイル編集では、差し替えなしでも分割長を変更して送れること', async () => {
      /** 分割長を差し替え時に限るのはローカルだけ（NAW-1476 BF-05） */
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openFileMenu(user, 0);
      await user.click(await screen.findByTestId('training-data-file-edit-settings'));
      const dialog = (await screen.findByTestId('training-data-edit-reference')).closest(
        '[role="dialog"]',
      ) as HTMLElement;
      expect(screen.queryByTestId('training-data-edit-chunk-size-readonly')).not.toBeInTheDocument();
      await user.click(within(dialog).getByRole('combobox'));
      await user.click(await within(dialog).findByText('大'));
      await user.click(screen.getByTestId('training-data-edit-submit'));

      await waitFor(() => expect(log.patchedFiles).toHaveLength(1));
      expect(log.patchedFiles[0].params.get('splitLength')).toBe('2000');
      expect(log.patchedFiles[0].hasFile).toBe(false);
    });

    test('選んだファイルを × で取り消すと、保存でファイルが送られず、書き換えた欄が戻ること', async () => {
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openFileMenu(user, 0);
      await user.click(await screen.findByTestId('training-data-file-edit-settings'));
      await user.upload(
        await screen.findByTestId('training-data-edit-file-input'),
        new File(['b'], 'new.pdf', { type: 'application/pdf' }),
      );
      expect(screen.getByTestId('training-data-edit-reference')).toHaveValue('new.pdf');

      // 画像以外はチップで出て、そこから取り消せる
      const chip = screen.getByTestId('training-data-edit-file-chip');
      await user.click(within(chip).getByRole('button'));

      expect(screen.queryByTestId('training-data-edit-file-chip')).not.toBeInTheDocument();
      expect(screen.getByTestId('training-data-edit-reference')).toHaveValue('manual-link');
      await user.click(screen.getByTestId('training-data-edit-submit'));

      await waitFor(() => expect(log.patchedFiles).toHaveLength(1));
      expect(log.patchedFiles[0].hasFile).toBe(false);
    });

    test('取り消したあとに同じファイルを選び直せること', async () => {
      mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openFileMenu(user, 0);
      await user.click(await screen.findByTestId('training-data-file-edit-settings'));
      const file = new File(['b'], 'new.pdf', { type: 'application/pdf' });
      await user.upload(await screen.findByTestId('training-data-edit-file-input'), file);
      await user.click(within(screen.getByTestId('training-data-edit-file-chip')).getByRole('button'));
      await user.upload(screen.getByTestId('training-data-edit-file-input'), file);

      expect(screen.getByTestId('training-data-edit-file-chip')).toBeInTheDocument();
      expect(screen.getByTestId('training-data-edit-reference')).toHaveValue('new.pdf');
    });

    test('リンク名が未設定のファイルは、入力するまで保存できないこと', async () => {
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openFileMenu(user, 1);
      await user.click(await screen.findByTestId('training-data-file-edit-settings'));
      await user.click(await screen.findByTestId('training-data-edit-submit'));

      expect(await screen.findByText('VALIDATION.REQUIRED')).toBeInTheDocument();
      expect(log.patchedFiles).toEqual([]);
    });

    test('新しいファイルを選んで保存すると、ファイルが送られること', async () => {
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openFileMenu(user, 0);
      await user.click(await screen.findByTestId('training-data-file-edit-settings'));
      await user.upload(
        await screen.findByTestId('training-data-edit-file-input'),
        new File(['b'], 'new.pdf', { type: 'application/pdf' }),
      );
      expect(screen.getByTestId('training-data-edit-reference')).toHaveValue('new.pdf');
      await user.click(screen.getByTestId('training-data-edit-submit'));

      await waitFor(() => expect(log.patchedFiles).toHaveLength(1));
      expect(log.patchedFiles[0].hasFile).toBe(true);
      expect(log.patchedFiles[0].params.get('name')).toBe('new.pdf');
    });

    test('スマートフォンの追加ボタンから、1 件ずつ追加できること', async () => {
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await user.click(screen.getByTestId('training-data-add-button-sp'));
      await user.upload(
        await screen.findByTestId('training-data-edit-file-input'),
        new File(['c'], 'sp.txt', { type: 'text/plain' }),
      );
      expect(screen.getByTestId('training-data-edit-display-name')).toHaveValue('sp');
      await user.click(screen.getByTestId('training-data-edit-submit'));

      await waitFor(() => expect(log.uploaded).toHaveLength(1));
      expect(log.uploaded[0].params.get('displayName')).toBe('sp');
      expect(log.uploaded[0].params.get('reference')).toBe('sp.txt');
    });
  });

  describe('更新者の欄', () => {
    test('クラウドは API の更新者名を出し、テナントの全ユーザーを取らないこと', async () => {
      let userListRequests = 0;
      server.use(
        http.get(mockPath(API_PATHS.ADMIN.USERS.LIST), () => {
          userListRequests += 1;
          return HttpResponse.json({ content: [], totalElements: 0, totalPages: 1, page: 0, size: 10 });
        }),
      );
      mockApis();
      await renderPage();

      const rows = screen.getAllByTestId('training-data-file-row');
      expect(within(rows[1]).getByTestId('training-data-file-updated-by')).toHaveTextContent('鈴木花子');
      expect(userListRequests).toBe(0);
    });

    test('名前が無いときは ID を出さず、削除されたユーザーと Unknown を出し分けること', async () => {
      const files = [
        { ...FIXTURE_FILES[0], updatedBy: null },
        { ...FIXTURE_FILES[1], updatedBy: null },
      ];
      mockApis({ files });
      await renderPage();

      const updaters = screen
        .getAllByTestId('training-data-file-updated-by')
        .map((cell) => cell.textContent);
      expect(updaters).toEqual([
        'LEARNING_DATA.UPDATED_BY_DELETED',
        'LEARNING_DATA.UPDATED_BY_DELETED',
      ]);
      expect(screen.queryByText('u1')).not.toBeInTheDocument();
      expect(screen.queryByText('u2')).not.toBeInTheDocument();
    });

    test('更新者を絞り込む選択肢が出ないこと', async () => {
      mockApis();
      await renderPage();

      expect(document.querySelector('[data-testid^="training-data-file-user"]')).toBeNull();
    });
  });

  describe('同期', () => {
    test('一括同期を押すと 3 秒待ってから同期され、一覧が読み直されること', async () => {
      const log = mockApis({ index: FIXTURE_LOCAL_INDEX });
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });
      const fileRequestsBefore = log.fileListParams.length;

      await user.click(screen.getByTestId('training-data-sync-button'));
      expect(log.synced).toEqual([]);

      await waitFor(() => expect(log.synced).toEqual([INDEX_ID]), { timeout: 8000 });
      await waitFor(() => expect(log.fileListParams.length).toBeGreaterThan(fileRequestsBefore));
    }, 15000);
  });

  describe('学習先フォルダの編集', () => {
    async function openEditFolder(user: ReturnType<typeof userEvent.setup>) {
      await user.click(screen.getByTestId('training-data-detail-menu-button'));
      await user.click(await screen.findByTestId('training-data-detail-edit-folder'));
      await screen.findByRole('dialog');
      await waitFor(() =>
        expect(screen.queryByTestId('admin-training-data-edit-folder-loading')).not.toBeInTheDocument(),
      );
    }

    test('ローカル接続のフォルダは現在の値が入り、接続サーバーは変えられないこと', async () => {
      mockApis({ index: FIXTURE_LOCAL_INDEX });
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openEditFolder(user);

      expect(screen.getByTestId('admin-training-data-edit-folder-name')).toHaveValue('社内規程');
      expect(screen.getByTestId('admin-training-data-edit-folder-fetch-id')).toHaveValue('fetch-1');
      expect(screen.getByTestId('admin-training-data-edit-folder-delete-id')).toHaveValue('delete-1');
      expect(screen.getByTestId('admin-training-data-edit-folder-learn-id')).toHaveValue('learn-1');
      // 登録済みの接続先が選ばれている
      expect(within(screen.getByRole('dialog')).getByText('ローカルB')).toBeInTheDocument();
      screen.getAllByRole('radio').forEach((radio) => expect(radio).toBeDisabled());
    });

    test('名前を変えて保存すると、全グループと現在の接続先を付けて更新されること', async () => {
      const log = mockApis({ index: FIXTURE_LOCAL_INDEX });
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openEditFolder(user);
      const name = screen.getByTestId('admin-training-data-edit-folder-name');
      await user.clear(name);
      await user.type(name, '新フォルダ名');
      await user.click(screen.getByTestId('admin-training-data-edit-folder-submit'));

      await waitFor(() => expect(log.patchedFolders).toHaveLength(1));
      expect(log.patchedFolders[0]).toMatchObject({
        name: '新フォルダ名',
        type: 'LOCAL',
        endpointIds: ['le2'],
        groupIds: ['g1', 'g2'],
        get: 'fetch-1',
        delete: 'delete-1',
        add: 'learn-1',
      });
      await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    });

    test('更新に成功したら、フィードバック一覧の学習先フォルダの一覧を取り直す印が付くこと', async () => {
      mockApis({ index: FIXTURE_LOCAL_INDEX });
      const { queryClient } = await renderPage();
      queryClient.setQueryData(LEARNING_FOLDERS_QUERY_KEY, []);
      const user = userEvent.setup({ applyAccept: false });

      await openEditFolder(user);
      await user.click(screen.getByTestId('admin-training-data-edit-folder-submit'));

      await waitFor(() =>
        expect(queryClient.getQueryState(LEARNING_FOLDERS_QUERY_KEY)?.isInvalidated).toBe(true),
      );
    });

    test('クラウド接続のフォルダは接続先とサービスIDの欄が出ず、既存の接続先で更新されること', async () => {
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openEditFolder(user);
      expect(screen.queryByTestId('admin-training-data-edit-folder-fetch-id')).not.toBeInTheDocument();
      await user.click(screen.getByTestId('admin-training-data-edit-folder-submit'));

      await waitFor(() => expect(log.patchedFolders).toHaveLength(1));
      expect(log.patchedFolders[0]).toMatchObject({
        type: 'SAAS_GLOBAL',
        endpointIds: ['v1', 'm1'],
      });
      expect(log.patchedFolders[0]).not.toHaveProperty('get');
    });

    test('名前を空にして保存すると必須エラーが出て、更新されないこと', async () => {
      const log = mockApis();
      await renderPage();
      const user = userEvent.setup({ applyAccept: false });

      await openEditFolder(user);
      await user.clear(screen.getByTestId('admin-training-data-edit-folder-name'));

      // 名前が空の間は保存ボタンが押せない（移植元の canSubmit）
      expect(screen.getByTestId('admin-training-data-edit-folder-submit')).toBeDisabled();
      expect(log.patchedFolders).toEqual([]);
    });
  });

  describe('学習先フォルダの削除', () => {
    test('確認して削除すると API が呼ばれ、前の画面へ戻ること', async () => {
      const log = mockApis();
      const { router } = await renderPage();
      const user = userEvent.setup({ applyAccept: false });
      const backSpy = vi.spyOn(router, 'navigate');

      await user.click(screen.getByTestId('training-data-detail-menu-button'));
      await user.click(await screen.findByTestId('training-data-detail-delete-folder'));
      expect(await screen.findByText('LEARNING_DATA.DELETE_FOLDER_CONFIRM_TITLE')).toBeInTheDocument();
      await user.click(screen.getByTestId('training-data-detail-delete-confirm'));

      await waitFor(() => expect(log.deletedFolders).toEqual([INDEX_ID]));
      await waitFor(() => expect(backSpy).toHaveBeenCalledWith(-1));
    });

    test('削除が終わってから前の画面へ戻り、学習先フォルダの一覧を取り直す印が付くこと', async () => {
      const log = mockApis();
      let respond: () => void = () => {};
      server.use(
        http.delete(DETAIL_PATH, ({ params }) => {
          log.deletedFolders.push(String(params.id));
          return new Promise<Response>((resolve) => {
            respond = () => resolve(new HttpResponse(null, { status: 204 }));
          });
        }),
      );
      const { router, queryClient } = await renderPage();
      queryClient.setQueryData(LEARNING_FOLDERS_QUERY_KEY, []);
      const user = userEvent.setup({ applyAccept: false });
      const backSpy = vi.spyOn(router, 'navigate');

      await user.click(screen.getByTestId('training-data-detail-menu-button'));
      await user.click(await screen.findByTestId('training-data-detail-delete-folder'));
      await user.click(await screen.findByTestId('training-data-detail-delete-confirm'));
      await waitFor(() => expect(log.deletedFolders).toEqual([INDEX_ID]));

      // 応答が返るまでは戻らない（戻ると削除前の一覧が出ることがある）
      expect(backSpy).not.toHaveBeenCalled();
      respond();
      await waitFor(() => expect(backSpy).toHaveBeenCalledWith(-1));
      expect(queryClient.getQueryState(LEARNING_FOLDERS_QUERY_KEY)?.isInvalidated).toBe(true);
    });

    test('削除に失敗したら前の画面へ戻らず詳細にとどまること', async () => {
      mockApis();
      server.use(http.delete(DETAIL_PATH, () => HttpResponse.json({ message: 'ng' }, { status: 500 })));
      const { router } = await renderPage();
      const user = userEvent.setup({ applyAccept: false });
      const backSpy = vi.spyOn(router, 'navigate');

      await user.click(screen.getByTestId('training-data-detail-menu-button'));
      await user.click(await screen.findByTestId('training-data-detail-delete-folder'));
      await user.click(await screen.findByTestId('training-data-detail-delete-confirm'));

      await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
      expect(backSpy).not.toHaveBeenCalled();
    });
  });

  describe('戻るボタン', () => {
    test('学習データの一覧へのリンクであること', async () => {
      mockApis();
      await renderPage();

      expect(screen.getByTestId('training-data-detail-back')).toHaveAttribute('href', '/admin/training-data');
    });
  });
});
