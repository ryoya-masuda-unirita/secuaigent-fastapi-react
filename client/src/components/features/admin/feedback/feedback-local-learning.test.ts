import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, describe, expect, test } from 'vitest';
import { useToastStore } from '@/components/shared/toast-store';
import { persistTenantId } from '@/lib/api-client';
import { API_PATHS } from '@/lib/constants/api-paths';
import { mockPath } from '@/mocks/utils';
import { FIXTURE_TENANT_ADMIN, setAuthUser } from '@/test/render-app';
import { server } from '@/test/setup';
import { LocalLearningResultUnknownError } from '@/components/features/admin/training-data/local-training-api';
import { addIfLocalFolder, LocalLearningReflectionError } from './feedback-local-learning';

const LOCAL_ENDPOINT = 'http://local-server.test/secuaigent';
const API_KEY = 'local-key';
const OPERATION_ID = '0123456789abcdef0123456789abcdef';
const LOCAL_URL = `${LOCAL_ENDPOINT}/api/admin/indexes/i1/additionalLeaning/operations/${OPERATION_ID}`;
const FIXTURE_RECEIPT = {
  id: 'file-1',
  indexId: 'i1',
  createdAt: '2026-11-23T09:00:00',
  status: 'ENABLE',
  operationId: OPERATION_ID,
};

interface Received {
  headers: Headers;
  /** multipart の項目名と値（ファイルは中身ではなく有無だけ確かめる） */
  fields: Map<string, string>;
}

const PART_PATTERN =
  /name="([^"]+)"(?:; filename="([^"]*)")?\r\n(?:[^\r\n]+\r\n)*\r\n([\s\S]*?)\r\n$/;

/** jsdom の `File` を含む本文は MSW の `formData()` で読めないため、本文を自前で読む */
async function readFields(request: Request): Promise<Map<string, string>> {
  const boundary = /boundary=(.+)$/.exec(request.headers.get('content-type') ?? '')?.[1] ?? '';
  const fields = new Map<string, string>();
  for (const part of (await request.text()).split(`--${boundary}`)) {
    const match = PART_PATTERN.exec(part.replace(/^\r\n/, ''));
    if (match) fields.set(match[1], match[3]);
  }
  return fields;
}

let localRequests: Received[];
let recorded: unknown[];
let cloudRequests: number;

interface FolderOverrides {
  type?: string;
  receipt?: unknown;
  localStatus?: number;
  recordStatus?: number;
}

/** 学習先フォルダ・接続先の取得と、ローカル用サーバーの追加学習・クラウドへの記録を差し替える */
function mockFolder({
  type = 'LOCAL',
  receipt = FIXTURE_RECEIPT,
  localStatus = 200,
  recordStatus = 204,
}: FolderOverrides = {}) {
  server.use(
    http.get(mockPath(API_PATHS.INDEXES.DETAIL(':id')), ({ params }) =>
      HttpResponse.json({
        id: String(params.id),
        tenantId: 'tenant',
        type,
        name: 'フォルダ',
        description: null,
        add: 'svc-add',
        delete: 'svc-delete',
        get: 'svc-get',
        tenantEndpoints: [{ type: 'LOCAL_SERVER', id: 'e1' }],
        groupIds: [],
        createdAt: '2026-11-01T09:00:00',
        updatedAt: '2026-11-01T09:00:00',
      }),
    ),
    http.get(mockPath(API_PATHS.LOCAL_SERVER.ENDPOINT(':endpointId')), () =>
      HttpResponse.json({ endpoint: LOCAL_ENDPOINT, apiKey: API_KEY }),
    ),
    http.post(LOCAL_URL, async ({ request }) => {
      localRequests.push({ headers: request.headers, fields: await readFields(request) });
      return localStatus === 200
        ? HttpResponse.json(receipt as Record<string, unknown>)
        : HttpResponse.json({ message: 'error' }, { status: localStatus });
    }),
    http.put(mockPath(API_PATHS.ADMIN.FEEDBACK_LEARNING_FILES.LOCAL(':indexId', ':fileId')), async ({ request }) => {
      recorded.push(await request.json());
      return new HttpResponse(null, { status: recordStatus });
    }),
    http.post(mockPath(API_PATHS.INDEXES.ADDITIONAL_LEARNING_OPERATION(':id', ':op')), () => {
      cloudRequests += 1;
      return new HttpResponse(null, { status: 204 });
    }),
  );
}

const CONTENT = new File(['内容'], '追加学習.md', { type: 'text/markdown' });
const BUILD_CONTENT = () => Promise.resolve(CONTENT);
const CONNECTION = {
  endpointId: 'e1',
  url: `${LOCAL_ENDPOINT}/`,
  add: 'svc-add',
  delete: 'svc-delete',
};

beforeEach(() => {
  localRequests = [];
  recorded = [];
  cloudRequests = 0;
  persistTenantId('test-tenant');
  setAuthUser(FIXTURE_TENANT_ADMIN);
  useToastStore.getState().clear();
});

afterEach(() => {
  setAuthUser(null);
  useToastStore.getState().clear();
});

describe('addIfLocalFolder', () => {
  test('sends the feedback with the operation id to the local server and records the file', async () => {
    /** ローカルのフォルダなら、操作 ID 付きの受け口へ feedbackId だけを送り、学習したファイルをクラウドの一覧へ記録すること */
    mockFolder();

    const file = await addIfLocalFolder('i1', { feedbackId: 'fb1' }, BUILD_CONTENT, OPERATION_ID);

    expect(file).toEqual(FIXTURE_RECEIPT);
    expect(localRequests).toHaveLength(1);
    expect(localRequests[0].headers.get('X-Server-Auth-Key')).toBe(API_KEY);
    expect(localRequests[0].fields.get('feedbackId')).toBe('fb1');
    expect(localRequests[0].fields.has('roomId')).toBe(false);
    expect(localRequests[0].fields.get('creationServiceName')).toBe('svc-add');
    expect(recorded).toEqual([{ feedbackId: 'fb1', createdAt: FIXTURE_RECEIPT.createdAt }]);
    expect(cloudRequests).toBe(0);
  });

  test('sends the room only with roomId', async () => {
    /** 満足度のルームは roomId だけを送ること */
    mockFolder();

    await addIfLocalFolder('i1', { roomId: 'r1' }, BUILD_CONTENT, OPERATION_ID);

    expect(localRequests[0].fields.get('roomId')).toBe('r1');
    expect(localRequests[0].fields.has('feedbackId')).toBe(false);
  });

  test('returns null and sends nothing when the folder is not LOCAL', async () => {
    /** クラウドのフォルダなら、ローカル用サーバーへ送らず null を返すこと */
    mockFolder({ type: 'SAAS_GLOBAL' });

    const file = await addIfLocalFolder('i1', { feedbackId: 'fb1' }, BUILD_CONTENT, OPERATION_ID);

    expect(file).toBeNull();
    expect(localRequests).toHaveLength(0);
  });

  test('does not record the file while an operation with a connection is running', async () => {
    /** 操作の途中（接続先あり）なら、追加を確かめてから操作の側で記録するため、ここでは記録しないこと */
    mockFolder();

    await addIfLocalFolder('i1', { feedbackId: 'fb1' }, BUILD_CONTENT, OPERATION_ID, CONNECTION);

    expect(localRequests).toHaveLength(1);
    expect(recorded).toHaveLength(0);
  });

  test('treats a receipt of another operation as an unknown result', async () => {
    /** 別の操作 ID の応答は、結果不明として扱うこと */
    mockFolder({ receipt: { ...FIXTURE_RECEIPT, operationId: 'f'.repeat(32) } });

    await expect(
      addIfLocalFolder('i1', { feedbackId: 'fb1' }, BUILD_CONTENT, OPERATION_ID),
    ).rejects.toBeInstanceOf(LocalLearningResultUnknownError);
    expect(recorded).toHaveLength(0);
  });

  test('rethrows an HTTP error from the local server without adding a second toast', async () => {
    /** ローカル用サーバーの HTTP エラーは、共通のトーストに任せて汎用エラーを重ねないこと */
    mockFolder({ localStatus: 500 });

    await expect(
      addIfLocalFolder('i1', { feedbackId: 'fb1' }, BUILD_CONTENT, OPERATION_ID),
    ).rejects.toThrow();
    expect(useToastStore.getState().toasts).toHaveLength(0);
  });

  test('keeps the receipt when recording to the cloud fails', async () => {
    /** クラウドへの記録だけ失敗したら、記録を再試行できるよう受領したファイルを持って失敗すること */
    mockFolder({ recordStatus: 500 });

    const error = await addIfLocalFolder(
      'i1',
      { feedbackId: 'fb1' },
      BUILD_CONTENT,
      OPERATION_ID,
    ).catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(LocalLearningReflectionError);
    expect((error as LocalLearningReflectionError).receipt).toEqual(FIXTURE_RECEIPT);
  });
});
