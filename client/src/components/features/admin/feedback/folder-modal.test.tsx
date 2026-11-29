import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';
import { persistTenantId } from '@/lib/api-client';
import { API_PATHS } from '@/lib/constants/api-paths';
import { mockPath } from '@/mocks/utils';
import { FIXTURE_TENANT_ADMIN, setAuthUser } from '@/test/render-app';
import { server } from '@/test/setup';
import type { FeedbackLearningFile } from '@/types/training-data.types';
import * as operation from './feedback-learning-operation';
import type { AddLearning } from './feedback-learning-operation';
import { CloudSourceError } from './feedback-learning-source';
import { FolderModal } from './folder-modal';

// 移植元 feedback-learning-dialog.component.acceptance.spec.ts（NAW-1419）の、ダイアログの表示の受入条件

const TARGET = { feedbackId: 'fb1' };
const FIXTURE_FOLDERS = [
  { id: 'cloud-a', name: 'クラウドA', type: 'SAAS_GLOBAL' },
  { id: 'cloud-b', name: 'クラウドB', type: 'SAAS_GLOBAL' },
];

let files: FeedbackLearningFile[];

function mockServer(initialFiles: FeedbackLearningFile[]) {
  files = [...initialFiles];
  const row = (folder: (typeof FIXTURE_FOLDERS)[number]) => ({
    ...folder,
    description: null,
    tenantEndpoints: [],
    groupIds: [],
    createdAt: '2026-11-01T09:00:00',
    updatedAt: '2026-11-01T09:00:00',
  });
  server.use(
    http.get(mockPath(API_PATHS.INDEXES.LIST), () =>
      HttpResponse.json({
        content: FIXTURE_FOLDERS.map(row),
        totalElements: FIXTURE_FOLDERS.length,
        number: 0,
        size: 100,
      }),
    ),
    http.get(mockPath(API_PATHS.INDEXES.DETAIL(':id')), ({ params }) =>
      HttpResponse.json(row(FIXTURE_FOLDERS.find((folder) => folder.id === params.id)!)),
    ),
    http.get(mockPath(API_PATHS.ADMIN.FEEDBACK_LEARNING_FILES.LIST), () => HttpResponse.json(files)),
    http.get(
      mockPath(API_PATHS.INDEXES.ADDITIONAL_LEARNING_OPERATION(':indexId', ':operationId')),
      () => HttpResponse.json({ state: 'UNOBSERVED' }),
    ),
  );
}

const OLD_FILE: FeedbackLearningFile = {
  id: 'old',
  indexId: 'cloud-a',
  createdAt: '2026-11-01T09:00:00',
  status: 'ENABLE',
};

const NEVER_ADD: AddLearning = () => Promise.reject(new Error('送らない'));

function renderModal(
  initialFolderId: string | null,
  add: AddLearning = NEVER_ADD,
  checkCloudSource: () => Promise<unknown> = () => Promise.resolve(),
) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onClose = vi.fn();
  render(
    <QueryClientProvider client={queryClient}>
      <FolderModal
        initialFolderId={initialFolderId}
        target={TARGET}
        add={add}
        onReload={() => undefined}
        onClose={onClose}
        checkCloudSource={checkCloudSource}
      />
    </QueryClientProvider>,
  );
  return { onClose };
}

const confirmButton = () => screen.getByTestId('feedback-learning-confirm-button');

async function chooseFolder(name: string) {
  await userEvent.click(await screen.findByTestId('feedback-learning-folder-trigger'));
  await userEvent.click(await screen.findByRole('option', { name: new RegExp(name) }));
}

beforeEach(() => {
  persistTenantId('test-tenant');
  setAuthUser(FIXTURE_TENANT_ADMIN);
});

afterEach(() => {
  setAuthUser(null);
});

describe('FolderModal', () => {
  test('shows that the folders could not be checked when the cloud source check fails', async () => {
    /** クラウド可否の本文照会が通信失敗したら、状態欄に確認できない案内を出すこと（NAW-1462） */
    mockServer([]);
    renderModal(null, NEVER_ADD, () => Promise.reject(new Error('network')));

    expect(await screen.findByText('FEEDBACK.LEARNING_FOLDER_CHECK_FAILED')).toBeInTheDocument();
  });

  test('hides the unregister button for the saved folder when the cloud source check fails', async () => {
    /** 照会の通信失敗で候補を確かめられないときは、登録済みのクラウド先に「学習を解除」を出さないこと */
    mockServer([OLD_FILE]);
    renderModal('cloud-a', NEVER_ADD, () => Promise.reject(new Error('network')));

    expect(await screen.findByText('FEEDBACK.LEARNING_FOLDER_CHECK_FAILED')).toBeInTheDocument();
    expect(
      screen.queryByTestId('feedback-learning-folder-clear-saved-button'),
    ).not.toBeInTheDocument();
  });

  test('does not show the check failure when the cloud source is only unconfirmed', async () => {
    /** 照会は成功しクラウドへ送れないだけなら、確認できない案内を出さないこと */
    mockServer([]);
    renderModal(null, NEVER_ADD, () =>
      Promise.reject(new CloudSourceError('unconfirmed', '確認できない')),
    );

    expect(await screen.findByTestId('feedback-learning-confirm-button')).toBeDisabled();
    await waitFor(() => expect(screen.queryByText('CHAT.LOADING')).not.toBeInTheDocument());
    expect(screen.queryByText('FEEDBACK.LEARNING_FOLDER_CHECK_FAILED')).not.toBeInTheDocument();
  });

  test('学習先が同じままでは確定できず、別の学習先を選ぶと「学習先を変更」と削除する件数を出すこと', async () => {
    mockServer([OLD_FILE]);
    renderModal('cloud-a');

    await waitFor(() => expect(confirmButton()).toHaveTextContent('FEEDBACK.ADD_LEARNING'));
    expect(confirmButton()).toBeDisabled();

    await chooseFolder('クラウドB');

    await waitFor(() => expect(confirmButton()).toBeEnabled());
    expect(confirmButton()).toHaveTextContent('FEEDBACK.CHANGE_LEARNING_FOLDER');
    expect(confirmButton()).toHaveAttribute('data-variant', 'primary');
    expect(screen.getByTestId('feedback-learning-summary')).toHaveTextContent(
      'FEEDBACK.LEARNING_REMOVE_CONFIRMATION',
    );
  });

  test('学習先を外すと「学習を解除」を危険色で出すこと', async () => {
    mockServer([OLD_FILE]);
    renderModal('cloud-a');
    await screen.findByTestId('feedback-learning-folder-clear-button');

    await userEvent.click(screen.getByTestId('feedback-learning-folder-clear-button'));

    await waitFor(() => expect(confirmButton()).toBeEnabled());
    expect(confirmButton()).toHaveTextContent('FEEDBACK.REMOVE_LEARNING');
    expect(confirmButton()).toHaveAttribute('data-variant', 'destructive');
  });

  test('学習データの無い評価に学習先を選ぶと「追加学習」で確定でき、済んだらダイアログを閉じること', async () => {
    mockServer([]);
    const add: AddLearning = (indexId, operationId, _connection, dispatch) =>
      dispatch!(async () => {
        const file = { id: operationId, indexId, createdAt: '2026-11-23T09:00:00', status: 'ENABLE' as const };
        files.push(file);
        return file;
      });
    const { onClose } = renderModal(null, add);

    await chooseFolder('クラウドA');
    await waitFor(() => expect(confirmButton()).toBeEnabled());
    expect(confirmButton()).toHaveTextContent('FEEDBACK.ADD_LEARNING');
    await userEvent.click(confirmButton());

    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  test('結果が分からない操作は「前の操作を続ける」で続けられ、旧データを残して選び直せること', async () => {
    mockServer([OLD_FILE]);
    const failing: AddLearning = (_indexId, _operationId, _connection, dispatch) =>
      dispatch!(async () => {
        throw new TypeError('Failed to fetch');
      });
    await expect(operation.execute(TARGET, 'cloud-b', failing, [OLD_FILE])).rejects.toThrow();

    renderModal('cloud-a');

    expect(await screen.findByTestId('feedback-learning-uncertain-status')).toHaveTextContent(
      'FEEDBACK.LEARNING_UNKNOWN_DESTINATION',
    );
    expect(confirmButton()).toHaveTextContent('FEEDBACK.LEARNING_CONTINUE_OPERATION');
    expect(confirmButton()).toBeEnabled();

    await userEvent.click(screen.getByTestId('feedback-learning-detach-button'));

    // 選び直した後は、終了した操作の結果確認・後片付けができる
    expect(await screen.findByTestId('feedback-learning-reconcile-button')).toBeInTheDocument();
    expect(screen.queryByTestId('feedback-learning-uncertain-status')).not.toBeInTheDocument();
    expect(operation.isBlockedDestination(TARGET, 'cloud-b')).toBe(true);
    expect(files).toEqual([OLD_FILE]);
  });
});
