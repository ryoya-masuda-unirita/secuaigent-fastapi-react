import i18n from 'i18next';
import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';
import { useToastStore } from '@/components/shared/toast-store';
import { ApiError, persistTenantId } from '@/lib/api-client';
import { API_PATHS } from '@/lib/constants/api-paths';
import { mockPath } from '@/mocks/utils';
import { FIXTURE_TENANT_ADMIN, setAuthUser } from '@/test/render-app';
import { server } from '@/test/setup';
import type { FeedbackLearningFile } from '@/types/training-data.types';
import * as operation from './feedback-learning-operation';
import { LearningTargetsChangedError, type AddLearning } from './feedback-learning-operation';
import { LearningContentFetchError } from './feedback-learning-source';

// 移植元 feedback-learning-operation.service.spec.ts・feedback-learning-dialog.component.acceptance.spec.ts の
// 操作の受入条件（追加が確かめられてから旧データを消す・結果不明は同じ操作 ID で照会して再試行する）を確かめる

const TARGET = { feedbackId: 'fb1' };
const FIXTURE_FOLDERS = [
  { id: 'cloud-a', name: 'クラウドA', type: 'SAAS_GLOBAL' },
  { id: 'cloud-b', name: 'クラウドB', type: 'SAAS_GLOBAL' },
];

interface ServerState {
  /** クラウドの学習ファイル（対象 fb1 のもの） */
  files: FeedbackLearningFile[];
  deleted: string[];
  stateRequests: string[];
  closeRequests: string[];
  /** 操作の状態照会の応答 */
  cloudState: operation.CloudOperationState;
}

let state: ServerState;

function learningFile(id: string, indexId: string): FeedbackLearningFile {
  return { id, indexId, createdAt: '2026-11-23T09:00:00', status: 'ENABLE' };
}

function mockServer(initialFiles: FeedbackLearningFile[] = []) {
  state = {
    files: [...initialFiles],
    deleted: [],
    stateRequests: [],
    closeRequests: [],
    cloudState: 'UNOBSERVED',
  };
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
    http.get(mockPath(API_PATHS.ADMIN.FEEDBACK_LEARNING_FILES.LIST), () =>
      HttpResponse.json(state.files),
    ),
    http.delete(
      mockPath(API_PATHS.ADMIN.FEEDBACK_LEARNING_FILES.FILE(':indexId', ':fileId')),
      ({ params }) => {
        state.files = state.files.filter((file) => file.id !== params.fileId);
        state.deleted.push(`${String(params.indexId)}/${String(params.fileId)}`);
        return new HttpResponse(null, { status: 204 });
      },
    ),
    http.get(
      mockPath(API_PATHS.INDEXES.ADDITIONAL_LEARNING_OPERATION(':indexId', ':operationId')),
      ({ params }) => {
        state.stateRequests.push(String(params.operationId));
        return HttpResponse.json({ state: state.cloudState });
      },
    ),
    http.post(
      mockPath(API_PATHS.INDEXES.ADDITIONAL_LEARNING_OPERATION_CLOSE(':indexId', ':operationId')),
      ({ params }) => {
        state.closeRequests.push(String(params.operationId));
        return HttpResponse.json({ state: 'CLOSED' });
      },
    ),
  );
}

/** クラウドへの追加学習。受けた操作 ID を記録し、学習ファイル（ID は操作 ID）を作って返す */
function cloudAdd(sent: string[]): AddLearning {
  return (indexId, operationId, _connection, dispatch) =>
    dispatch!(async () => {
      sent.push(`${indexId}/${operationId}`);
      const file = learningFile(operationId, indexId);
      state.files.push(file);
      return file;
    });
}

/** 送ったが応答が届かなかった追加学習（サーバー側では登録された） */
function lostResponseAdd(sent: string[]): AddLearning {
  return (indexId, operationId, _connection, dispatch) =>
    dispatch!(async () => {
      sent.push(`${indexId}/${operationId}`);
      state.files.push(learningFile(operationId, indexId));
      throw new TypeError('Failed to fetch');
    });
}

/** 最後に出たトーストの文言 */
const lastToast = () => useToastStore.getState().toasts.slice(-1)[0]?.message;

const keysOf = (summaries: operation.LearningFileSummary[]) =>
  summaries.flatMap(({ indexId, fileIds }) => fileIds.map((id) => ({ id, indexId })));

beforeEach(() => {
  persistTenantId('test-tenant');
  setAuthUser(FIXTURE_TENANT_ADMIN);
  useToastStore.getState().clear();
  // 案内はキーで確かめる（このテストでは辞書を読み込まない）
  vi.spyOn(i18n, 't').mockImplementation(((key: string) => key) as never);
});

afterEach(() => {
  setAuthUser(null);
  useToastStore.getState().clear();
  vi.restoreAllMocks();
});

describe('feedback learning operation', () => {
  test('adds to a folder with a new operation id when the feedback has no learning data', async () => {
    /** 学習データの無い評価は、操作 ID を発行して追加し、終わったら途中の操作を残さないこと */
    mockServer();
    const sent: string[] = [];

    await operation.execute(TARGET, 'cloud-a', cloudAdd(sent), null);

    expect(sent).toHaveLength(1);
    expect(sent[0]).toMatch(/^cloud-a\/[0-9a-f]{32}$/);
    expect(operation.pendingDestination(TARGET)).toBeUndefined();
  });

  test('deletes the old data only after the addition to the new folder is confirmed', async () => {
    /** 学習先の変更は、新しい学習先への追加を確かめてから旧データを削除すること */
    mockServer([learningFile('old', 'cloud-a')]);
    const sent: string[] = [];
    const confirmed = keysOf(await operation.describe(TARGET));

    await operation.execute(TARGET, 'cloud-b', cloudAdd(sent), confirmed);

    expect(sent).toHaveLength(1);
    expect(state.deleted).toEqual(['cloud-a/old']);
    expect(state.files.map((file) => file.indexId)).toEqual(['cloud-b']);
    expect(operation.pendingDestination(TARGET)).toBeUndefined();
  });

  test('removes every learning data when the destination is cleared', async () => {
    /** 学習の解除は、確認した学習データをすべて削除すること */
    mockServer([learningFile('old', 'cloud-a')]);
    const confirmed = keysOf(await operation.describe(TARGET));

    await operation.execute(TARGET, null, cloudAdd([]), confirmed);

    expect(state.deleted).toEqual(['cloud-a/old']);
    expect(state.files).toEqual([]);
  });

  test('does not delete anything when the learning data changed after confirmation', async () => {
    /** 確認した後に学習データが変わったら、何も消さずに確認し直させること */
    mockServer([learningFile('old', 'cloud-a')]);
    const confirmed = keysOf(await operation.describe(TARGET));
    state.files.push(learningFile('other', 'cloud-a'));

    await expect(
      operation.execute(TARGET, null, cloudAdd([]), confirmed),
    ).rejects.toBeInstanceOf(LearningTargetsChangedError);
    expect(state.deleted).toEqual([]);
    expect(lastToast()).toBe('FEEDBACK.LEARNING_DATA_CHANGED');
  });

  test('keeps the old data and finds the addition by the same operation id when the response is lost', async () => {
    /** 応答が届かなくても、同じ操作 ID の学習ファイルを照合して追加を確かめ、二重に送らないこと */
    mockServer([learningFile('old', 'cloud-a')]);
    const sent: string[] = [];
    const confirmed = keysOf(await operation.describe(TARGET));

    await operation.execute(TARGET, 'cloud-b', lostResponseAdd(sent), confirmed);

    expect(sent).toHaveLength(1);
    expect(state.deleted).toEqual(['cloud-a/old']);
  });

  test('marks the result as unknown and retries with the same operation id when it is retryable', async () => {
    /** 結果が分からなければ旧データを残し、もう一度確定すると状態照会のうえ同じ操作 ID で再試行すること */
    mockServer([learningFile('old', 'cloud-a')]);
    const sent: string[] = [];
    const confirmed = keysOf(await operation.describe(TARGET));
    const failingAdd: AddLearning = (indexId, operationId, _connection, dispatch) =>
      dispatch!(async () => {
        sent.push(`${indexId}/${operationId}`);
        throw new TypeError('Failed to fetch');
      });

    await expect(operation.execute(TARGET, 'cloud-b', failingAdd, confirmed)).rejects.toThrow();
    expect(operation.resultUncertain(TARGET)).toBe(true);
    expect(state.deleted).toEqual([]);
    expect(lastToast()).toBe('FEEDBACK.LEARNING_RESULT_UNKNOWN');

    state.cloudState = 'RETRYABLE';
    const operationId = operation.pendingOperationId(TARGET)!;
    await operation.execute(TARGET, 'cloud-b', cloudAdd(sent), confirmed, operationId);

    expect(sent).toEqual([`cloud-b/${operationId}`, `cloud-b/${operationId}`]);
    expect(state.stateRequests).toContain(operationId);
    expect(state.deleted).toEqual(['cloud-a/old']);
  });

  test('lets the user choose again while keeping the old data and blocks the unknown folder', async () => {
    /** 結果不明の操作は旧データを残して選び直せ、結果が分かるまでその学習先は選べないこと */
    mockServer([learningFile('old', 'cloud-a')]);
    const confirmed = keysOf(await operation.describe(TARGET));
    const failingAdd: AddLearning = (_indexId, _operationId, _connection, dispatch) =>
      dispatch!(async () => {
        throw new TypeError('Failed to fetch');
      });
    await expect(operation.execute(TARGET, 'cloud-b', failingAdd, confirmed)).rejects.toThrow();
    const operationId = operation.pendingOperationId(TARGET)!;

    await operation.detach(TARGET, operationId);

    expect(operation.pendingDestination(TARGET)).toBeUndefined();
    expect(operation.isBlockedDestination(TARGET, 'cloud-b')).toBe(true);
    expect(operation.hasDetached(TARGET)).toBe(true);
    expect(state.files.map((file) => file.id)).toEqual(['old']);

    state.cloudState = 'SUCCEEDED';
    await operation.reconcileDetached(TARGET);

    expect(operation.hasDetached(TARGET)).toBe(false);
    expect(operation.isBlockedDestination(TARGET, 'cloud-b')).toBe(false);
  });

  test('closes a pending server cleanup before choosing again', async () => {
    /** サーバーの後片付けが未完了（503）の操作は、クローズしてから選び直せること */
    mockServer();
    const cleanupPending: AddLearning = (_indexId, _operationId, _connection, dispatch) =>
      dispatch!(async () => {
        throw new ApiError({
        status: 503,
        body: { message: 'LEARNING_OPERATION_CLEANUP_PENDING' },
        method: 'POST',
        path: '/api',
      });
      });
    await expect(operation.execute(TARGET, 'cloud-a', cleanupPending, null)).rejects.toThrow();
    expect(operation.cleanupPendingDestination(TARGET)).toBe('cloud-a');
    expect(lastToast()).toBe(
      'FEEDBACK.LEARNING_CLEANUP_PENDING',
    );

    const operationId = operation.pendingOperationId(TARGET)!;
    await operation.closePendingCleanup(TARGET, operationId);

    expect(state.closeRequests).toEqual([operationId]);
    expect(operation.pendingDestination(TARGET)).toBeUndefined();
  });

  test('does not send when the request is rejected before the addition', async () => {
    /** 送る前に断られた（本文を作れないなど）ときは、途中の操作を残さないこと */
    mockServer();
    const rejected: AddLearning = async () => {
      throw new Error('この回答はクラウドへ追加学習できません');
    };

    await expect(operation.execute(TARGET, 'cloud-a', rejected, null)).rejects.toThrow();

    expect(operation.pendingDestination(TARGET)).toBeUndefined();
  });

  test('releases the operation when the content could not be fetched before the first send', async () => {
    /** 初回の追加で本文の取得通信が失敗したら、結果不明を残さず、選び直して 1 回だけ登録できること（NAW-1462 BF-07） */
    mockServer();
    const sent: string[] = [];
    const fetchFailed: AddLearning = async () => {
      throw new LearningContentFetchError('本文を取れない', new ApiError({ status: 503, body: null, method: 'POST', path: '/x' }));
    };

    await expect(operation.execute(TARGET, 'cloud-a', fetchFailed, null)).rejects.toThrow(
      LearningContentFetchError,
    );

    expect(operation.pendingDestination(TARGET)).toBeUndefined();
    expect(operation.resultUncertain(TARGET)).toBe(false);
    expect(lastToast()).not.toBe('FEEDBACK.LEARNING_RESULT_UNKNOWN');

    await operation.execute(TARGET, 'cloud-a', cloudAdd(sent), null);
    expect(sent).toHaveLength(1);
  });

  test('keeps the operation id when the content could not be fetched while retrying a sent addition', async () => {
    /** 登録を送って結果が分からない操作の再送で本文を取れなくても、元の操作 ID と結果不明を残すこと（NAW-1462 BF-07） */
    mockServer();
    const failingAdd: AddLearning = (_indexId, _operationId, _connection, dispatch) =>
      dispatch!(async () => {
        throw new TypeError('Failed to fetch');
      });
    await expect(operation.execute(TARGET, 'cloud-a', failingAdd, null)).rejects.toThrow();
    const operationId = operation.pendingOperationId(TARGET)!;
    expect(operation.resultUncertain(TARGET)).toBe(true);

    state.cloudState = 'RETRYABLE';
    const fetchFailed: AddLearning = async () => {
      throw new LearningContentFetchError('本文を取れない', new ApiError({ status: 503, body: null, method: 'POST', path: '/x' }));
    };
    // 送ったか分からない操作のまま、続きの確認で失敗を返す（未送信として保留を解除しない）
    await expect(
      operation.execute(TARGET, 'cloud-a', fetchFailed, null, operationId),
    ).rejects.toThrow();

    expect(operation.pendingOperationId(TARGET)).toBe(operationId);
    expect(operation.resultUncertain(TARGET)).toBe(true);
  });

  test('separates operations by the signed-in user', async () => {
    /** 途中の操作はログイン中のユーザーごとに持ち、別のユーザーには見せないこと */
    mockServer();
    await expect(
      operation.execute(
        TARGET,
        'cloud-a',
        (_indexId, _operationId, _connection, dispatch) =>
          dispatch!(async () => {
            throw new TypeError('Failed to fetch');
          }),
        null,
      ),
    ).rejects.toThrow();
    expect(operation.pendingDestination(TARGET)).toBe('cloud-a');

    setAuthUser({ ...FIXTURE_TENANT_ADMIN, id: 'another-user' });

    expect(operation.pendingDestination(TARGET)).toBeUndefined();
  });
});

describe('saved operation records', () => {
  test('treats an unreadable record as no pending operation and removes it', () => {
    /** 読めない記録が残っていても学習先ダイアログが開けるよう、途中の操作なしとして記録を消すこと */
    const key = JSON.stringify(['pending-feedback-learning', 'test-tenant', FIXTURE_TENANT_ADMIN.id, 'feedback', 'fb1']);
    localStorage.setItem(key, '{broken');
    vi.spyOn(console, 'error').mockImplementation(() => undefined);

    expect(operation.pendingDestination(TARGET)).toBeUndefined();
    expect(localStorage.getItem(key)).toBeNull();
  });
});
