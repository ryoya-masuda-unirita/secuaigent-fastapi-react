import { afterEach, beforeEach } from 'vitest';
import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { API_PATHS } from '@/lib/constants/api-paths';
import { MOCK_LOCAL_SERVER_URL } from '@/mocks/handlers/training-data';
import { mockPath } from '@/mocks/utils';
import { server } from '@/test/setup';
import { FIXTURE_TENANT_ADMIN, renderApp, setAuthUser } from '@/test/render-app';
import { useTrainingDataStore } from '@/store/training-data-store';

export const INDEX_ID = 'i1';

type IndexFixture = Record<string, unknown> & { id: string };

export const FIXTURE_CLOUD_INDEX: IndexFixture = {
  id: INDEX_ID,
  tenantId: 'tenant',
  type: 'SAAS_GLOBAL',
  name: '製品マニュアル',
  description: '説明文',
  tenantEndpoints: [
    { id: 'v1', tenantId: 'tenant', type: 'VDB', endpointName: 'VDB', endpoint: 'http://x' },
    {
      id: 'm1',
      tenantId: 'tenant',
      type: 'AZURE_OPENAI_EMBEDDING',
      endpointName: 'Embedding',
      endpoint: 'http://x',
    },
  ],
  groupIds: ['g1'],
  add: null,
  delete: null,
  get: null,
  createdAt: '2026-10-01T09:00:00',
  updatedAt: '2026-10-01T12:00:00',
};

export const FIXTURE_LOCAL_INDEX: IndexFixture = {
  ...FIXTURE_CLOUD_INDEX,
  type: 'LOCAL',
  name: '社内規程',
  tenantEndpoints: [
    { id: 'le2', tenantId: 'tenant', type: 'LOCAL_SERVER', endpointName: 'ローカルB', endpoint: 'http://x' },
  ],
  add: 'learn-1',
  delete: 'delete-1',
  get: 'fetch-1',
};

/** backend の FileResponse の形。表示名が無いファイルはファイル名を表示名にする */
export const FIXTURE_FILES = [
  {
    id: 'f1',
    tenantId: 'tenant',
    fileName: 'manual.pdf',
    displayName: '製品マニュアル',
    reference: 'manual-link',
    status: 'ENABLE',
    userId: 'u1',
    indexId: INDEX_ID,
    storageUrl: null,
    feedbackId: null,
    roomId: null,
    createdAt: '2026-11-01T09:00:00',
    updatedAt: '2026-11-01T09:05:00',
    updatedBy: '山田太郎',
  },
  {
    id: 'f2',
    tenantId: 'tenant',
    fileName: 'rules.txt',
    displayName: null,
    reference: null,
    status: 'DISABLE',
    userId: 'u2',
    indexId: INDEX_ID,
    storageUrl: null,
    feedbackId: null,
    roomId: null,
    createdAt: '2026-11-02T09:00:00',
    updatedAt: '2026-11-02T09:05:00',
    updatedBy: '鈴木花子',
  },
];

export const DETAIL_PATH = mockPath(API_PATHS.INDEXES.DETAIL(':id'));
export const FILES_PATH = mockPath(API_PATHS.INDEXES.FILES(':id'));
export const FILE_PATH = mockPath(API_PATHS.INDEXES.FILE(':id', ':fileId'));
export const SYNC_PATH = mockPath(API_PATHS.INDEXES.SYNC(':id'));
export const LOCAL_FILES_PATH = `${MOCK_LOCAL_SERVER_URL}/${API_PATHS.LOCAL_SERVER.FILES(':id')}`;
export const LOCAL_FILE_PATH = `${MOCK_LOCAL_SERVER_URL}/${API_PATHS.LOCAL_SERVER.FILE(':id', ':fileId')}`;
export const LOCAL_FILE_DELETION_PATH = `${MOCK_LOCAL_SERVER_URL}/${API_PATHS.LOCAL_SERVER.FILE_DELETION(':id', ':fileId')}`;
export const LOCAL_DELETION_STATUS_PATH = `${MOCK_LOCAL_SERVER_URL}/${API_PATHS.LOCAL_SERVER.FILE_DELETION_STATUS(':id', ':fileId')}`;
export const DELETION_REFLECTION_PATH = mockPath(
  API_PATHS.ADMIN.FEEDBACK_LEARNING_FILES.LOCAL(':id', ':fileId'),
);
export const LOCAL_SYNC_PATH = `${MOCK_LOCAL_SERVER_URL}/${API_PATHS.LOCAL_SERVER.SYNC(':id')}`;
export const ENDPOINTS_PATH = mockPath(API_PATHS.ADMIN.TENANTS.ENDPOINTS_BY_TYPE(':type'));
export const GROUPS_PATH = mockPath(API_PATHS.ADMIN.GROUPS.LIST);

interface RequestLog {
  fileListParams: URLSearchParams[];
  patchedFolders: Record<string, unknown>[];
  patchedFiles: { fileId: string; params: URLSearchParams; hasFile: boolean }[];
  uploaded: { params: URLSearchParams }[];
  deletedFiles: string[];
  deletedFolders: string[];
  synced: string[];
  /** ローカル用サーバー（接続先）へ届いたファイルの操作 */
  localRequests: { method: string; path: string; authKey: string | null }[];
  reflectedDeletions: string[];
  /** クラウドの API へ届いたファイルの操作 */
  cloudFileRequests: string[];
  /** ローカル用サーバーへ届いたファイルの更新で送られた分割長（送られなければ null） */
  localSplitLengths: (string | null)[];
}

interface MockOptions {
  index?: IndexFixture;
  /** backend は更新者名を持たないファイルでは `updatedBy` を返さない（null） */
  files?: (Omit<(typeof FIXTURE_FILES)[number], 'updatedBy'> & { updatedBy: string | null })[];
  detailFails?: boolean;
}

function recordLocal(log: RequestLog, request: Request) {
  log.localRequests.push({
    method: request.method,
    path: new URL(request.url).pathname,
    authKey: request.headers.get('X-Server-Auth-Key'),
  });
}

/** 詳細・ファイル・接続先・グループ・各更新系の API を差し替え、受けたリクエストを記録する */
export function mockApis(options: MockOptions = {}): RequestLog {
  const log: RequestLog = {
    fileListParams: [],
    patchedFolders: [],
    patchedFiles: [],
    uploaded: [],
    deletedFiles: [],
    deletedFolders: [],
    synced: [],
    localRequests: [],
    reflectedDeletions: [],
    cloudFileRequests: [],
    localSplitLengths: [],
  };
  const index = options.index ?? FIXTURE_CLOUD_INDEX;
  const files = options.files ?? FIXTURE_FILES;

  server.use(
    // ローカルのフォルダのファイル操作は、クラウドではなく接続先（ローカル用サーバー）へ送られる。
    // クラウド側のパスは先頭がワイルドカードでローカル用サーバーの URL にも一致するため、先に登録する
    http.get(LOCAL_FILES_PATH, ({ request }) => {
      recordLocal(log, request);
      log.fileListParams.push(new URL(request.url).searchParams);
      return HttpResponse.json({
        content: files,
        totalElements: files.length,
        number: 0,
        size: 10,
      });
    }),
    http.patch(LOCAL_FILE_PATH, async ({ request }) => {
      recordLocal(log, request);
      // jsdom の File を含む multipart は formData() で読めないため、本文から分割長の項目だけ取り出す
      const body = await request.text();
      log.localSplitLengths.push(/name="splitLength"\r\n\r\n([^\r\n]*)/.exec(body)?.[1] ?? null);
      return new HttpResponse(null, { status: 204 });
    }),
    http.delete(LOCAL_FILE_PATH, ({ request }) => {
      recordLocal(log, request);
      return new HttpResponse(null, { status: 204 });
    }),
    http.delete(LOCAL_FILE_DELETION_PATH, ({ request }) => {
      recordLocal(log, request);
      return new HttpResponse(null, { status: 204 });
    }),
    http.get(LOCAL_DELETION_STATUS_PATH, ({ request }) => {
      recordLocal(log, request);
      return HttpResponse.json(true);
    }),
    http.delete(DELETION_REFLECTION_PATH, ({ params }) => {
      log.reflectedDeletions.push(String(params.fileId));
      return new HttpResponse(null, { status: 204 });
    }),
    http.post(LOCAL_SYNC_PATH, ({ params }) => {
      log.synced.push(String(params.id));
      return new HttpResponse(null, { status: 204 });
    }),
    http.get(DETAIL_PATH, () =>
      options.detailFails ? HttpResponse.json({ message: 'ng' }, { status: 404 }) : HttpResponse.json(index),
    ),
    http.patch(DETAIL_PATH, async ({ request }) => {
      const body = (await request.json()) as Record<string, unknown>;
      log.patchedFolders.push(body);
      return HttpResponse.json({ ...index, ...body });
    }),
    http.delete(DETAIL_PATH, ({ params }) => {
      log.deletedFolders.push(String(params.id));
      return new HttpResponse(null, { status: 204 });
    }),
    http.post(SYNC_PATH, ({ params }) => {
      log.synced.push(String(params.id));
      return new HttpResponse(null, { status: 204 });
    }),
    http.get(FILES_PATH, ({ request }) => {
      log.cloudFileRequests.push('GET files');
      log.fileListParams.push(new URL(request.url).searchParams);
      return HttpResponse.json({
        content: files,
        totalElements: files.length,
        number: 0,
        size: 10,
      });
    }),
    http.post(FILES_PATH, async ({ request }) => {
      log.cloudFileRequests.push('POST files');
      // jsdom の File は undici の formData() で読めないため、本文は読まずにクエリだけ記録する
      log.uploaded.push({ params: new URL(request.url).searchParams });
      return HttpResponse.json(files[0]);
    }),
    http.patch(FILE_PATH, async ({ request, params }) => {
      const hasFile = (request.headers.get('content-type') ?? '').includes('multipart');
      log.patchedFiles.push({
        fileId: String(params.fileId),
        params: new URL(request.url).searchParams,
        hasFile,
      });
      return HttpResponse.json(files[0]);
    }),
    http.delete(FILE_PATH, ({ params }) => {
      log.cloudFileRequests.push('DELETE file');
      log.deletedFiles.push(String(params.fileId));
      return new HttpResponse(null, { status: 204 });
    }),
    http.get(ENDPOINTS_PATH, ({ params }) => {
      const type = String(params.type);
      const rows: Record<string, { id: string; endpointName: string }[]> = {
        LOCAL_SERVER: [
          { id: 'le1', endpointName: 'ローカルA' },
          { id: 'le2', endpointName: 'ローカルB' },
        ],
        VDB: [{ id: 'v1', endpointName: 'VDB' }],
        AZURE_OPENAI_EMBEDDING: [{ id: 'm1', endpointName: 'Embedding' }],
      };
      return HttpResponse.json(
        (rows[type] ?? []).map((row) => ({ ...row, tenantId: 'tenant', type, endpoint: 'http://x' })),
      );
    }),
    http.get(GROUPS_PATH, () =>
      HttpResponse.json({ data: [{ id: 'g1', name: 'g1' }, { id: 'g2', name: 'g2' }], total: 2, page: 0, size: 100 }),
    ),
  );
  return log;
}

export async function renderPage() {
  setAuthUser(FIXTURE_TENANT_ADMIN);
  const result = renderApp(`/admin/training-data/${INDEX_ID}`);
  // 画面の読み込み（遅延 import）は、全件を並列で流すと 1 秒の既定では足りないことがある
  await screen.findByText('製品マニュアル', { selector: 'p' }, { timeout: 10000 });
  return result;
}

export async function openFileMenu(user: ReturnType<typeof userEvent.setup>, rowIndex: number) {
  const row = screen.getAllByTestId('training-data-file-row')[rowIndex];
  await user.click(within(row).getByTestId('training-data-file-menu-button'));
}

beforeEach(() => {
  useTrainingDataStore.getState().resetFilesFilter();
});

afterEach(() => {
  setAuthUser(null);
});
