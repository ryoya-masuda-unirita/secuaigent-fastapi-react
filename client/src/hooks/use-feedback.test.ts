import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, describe, expect, test } from 'vitest';
import { LearningContentFetchError } from '@/components/features/admin/feedback/feedback-learning-source';
import { useToastStore } from '@/components/shared/toast-store';
import { ApiError, persistTenantId } from '@/lib/api-client';
import { API_PATHS } from '@/lib/constants/api-paths';
import { mockPath } from '@/mocks/utils';
import { FIXTURE_TENANT_ADMIN, setAuthUser } from '@/test/render-app';
import { server } from '@/test/setup';
import { createAddLearning } from './use-feedback';

// 本文の作成に失敗したときの共通の追加処理（移植元 NAW-1462 6156137b5・1548fca2a）

const OPERATION_ID = '0123456789abcdef0123456789abcdef';

let learningRequests: number;

/** 学習先フォルダの種類と、クラウドの追加学習 API を差し替える */
function mockFolder(type: 'LOCAL' | 'SAAS_GLOBAL') {
  learningRequests = 0;
  server.use(
    http.get(mockPath(API_PATHS.INDEXES.DETAIL(':id')), ({ params }) =>
      HttpResponse.json({
        id: String(params.id),
        tenantId: 'tenant',
        type,
        name: 'フォルダ',
        description: null,
        tenantEndpoints: [{ type: 'LOCAL_SERVER', id: 'e1' }],
        groupIds: [],
        createdAt: '2026-11-01T09:00:00',
        updatedAt: '2026-11-01T09:00:00',
      }),
    ),
    http.post(
      mockPath(API_PATHS.INDEXES.ADDITIONAL_LEARNING_OPERATION(':indexId', ':operationId')),
      () => {
        learningRequests += 1;
        return HttpResponse.json({});
      },
    ),
  );
}

const fetchFailure = () =>
  new ApiError({ status: 503, body: null, method: 'POST', path: '/api/messages/contents' });

beforeEach(() => {
  persistTenantId('test-tenant');
  setAuthUser(FIXTURE_TENANT_ADMIN);
  useToastStore.getState().clear();
});

afterEach(() => {
  setAuthUser(null);
  useToastStore.getState().clear();
});

describe('createAddLearning', () => {
  test('wraps a content fetch failure for a cloud folder and does not send', async () => {
    /** クラウド先で本文取得の通信が失敗したら、登録前の失敗として包み、登録を送らないこと */
    mockFolder('SAAS_GLOBAL');
    const add = createAddLearning({
      target: { feedbackId: 'fb1' },
      buildContent: () => Promise.reject(fetchFailure()),
    });

    const error = await add('i1', OPERATION_ID, null).catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(LearningContentFetchError);
    expect((error as LearningContentFetchError).cause).toBeInstanceOf(ApiError);
    expect(learningRequests).toBe(0);
  });

  test('wraps a content fetch failure for a local folder without an extra toast', async () => {
    /** ローカル先で本文取得の通信が失敗しても包み、共通の失敗トーストを重ねないこと */
    mockFolder('LOCAL');
    const add = createAddLearning({
      target: { feedbackId: 'fb1' },
      buildContent: () => Promise.reject(fetchFailure()),
    });

    await expect(add('i1', OPERATION_ID)).rejects.toBeInstanceOf(LearningContentFetchError);
    expect(useToastStore.getState().toasts).toEqual([]);
  });

  test('shows the general error toast for an unexpected failure while building a local content', async () => {
    /** ローカル先で本文作成中に想定外の失敗が起きたら、共通の失敗トーストを出すこと */
    mockFolder('LOCAL');
    const add = createAddLearning({
      target: { feedbackId: 'fb1' },
      buildContent: () => Promise.reject(new TypeError('壊れた応答')),
    });

    await expect(add('i1', OPERATION_ID)).rejects.toBeInstanceOf(TypeError);
    expect(useToastStore.getState().toasts).toHaveLength(1);
  });

  test('passes other errors through unchanged', async () => {
    /** 送れない理由など通信以外の失敗は、そのまま返すこと */
    mockFolder('SAAS_GLOBAL');
    const reason = new Error('送れない');
    const add = createAddLearning({
      target: { feedbackId: 'fb1' },
      buildContent: () => Promise.reject(reason),
    });

    await expect(add('i1', OPERATION_ID, null)).rejects.toBe(reason);
  });
});
