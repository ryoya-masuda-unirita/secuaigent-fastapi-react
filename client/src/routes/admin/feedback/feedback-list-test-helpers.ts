import { afterEach, expect, vi } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { useToastStore } from '@/components/shared/toast-store';
import { API_PATHS } from '@/lib/constants/api-paths';
import { mockPath } from '@/mocks/utils';
import { server } from '@/test/setup';
import { FIXTURE_TENANT_ADMIN, renderApp, setAuthUser } from '@/test/render-app';

const FIXTURE_FOLDERS = [
  { id: 'folder-1', name: 'フォルダA', type: 'SAAS_GLOBAL', tenantEndpoints: [], groupIds: [] },
  { id: 'folder-2', name: 'フォルダB', type: 'SAAS_GLOBAL', tenantEndpoints: [], groupIds: [] },
];

const PAGE_META = { totalElements: 12, number: 0, size: 5, totalPages: 3 };

export const FIXTURE_ACCURACY = {
  feedbacks: {
    content: [
      {
        id: 'fb1',
        tenantId: 't',
        userId: 'u1',
        messageId: 'm1',
        message: {
          assistantId: 'a1',
          assistantName: '営業アシスタント',
          content: {
            question: '**見積**の<b>出し方</b>は?',
            answer: '[手順](http://x)を確認',
          },
        },
        rating: 'GOOD',
        indexId: 'folder-1',
        createdAt: '2026-11-01T09:05:00',
        updatedAt: '2026-11-01T09:05:00',
      },
      {
        id: 'fb2',
        tenantId: 't',
        userId: 'u1',
        messageId: 'm2',
        message: {
          assistantId: null,
          assistantName: null,
          content: { question: '質問2', answer: '回答2' },
        },
        rating: 'BAD',
        indexId: null,
        createdAt: '2026-10-01T12:00:00',
        updatedAt: '2026-10-01T12:00:00',
      },
    ],
    ...PAGE_META,
    numberOfElements: 2,
  },
  assistantIdToServerMap: {},
};

const FIXTURE_SATISFACTION = {
  feedbacks: {
    content: [
      {
        id: 'rf1',
        tenantId: 't',
        userId: 'u1',
        userName: '山田太郎',
        roomId: 'room1',
        room: {
          id: 'room1',
          name: '見積相談',
          defaultAssistantId: 'a1',
          defaultAssistantName: '営業アシスタント',
          rating: 'VERY_GOOD',
        },
        rating: 'VERY_GOOD',
        indexId: 'folder-2',
        createdAt: '2026-11-02T10:00:00',
        updatedAt: '2026-11-02T10:00:00',
      },
    ],
    ...PAGE_META,
    numberOfElements: 1,
  },
};

const FIXTURE_USERS = {
  feedbacks: {
    content: [
      {
        user: { id: 'uuid1', userId: 'taro', displayName: 'feedback側の名前' },
        responded: true,
        isResponded: true,
        feedbackMessageCount: 7,
        feedbackRoomCount: {
          excellent: 5,
          veryGood: 4,
          good: 3,
          average: 2,
          poor: 1,
        },
        updatedAt: '2026-11-03T08:30:00',
      },
    ],
    ...PAGE_META,
    numberOfElements: 1,
  },
};

/** 直近の追加学習で FormData に追加した項目（content はファイル名） */
const pending: { fields: Record<string, string>; file: File | null } = {
  fields: {},
  file: null,
};

interface RequestLog {
  accuracy: URLSearchParams[];
  satisfaction: URLSearchParams[];
  users: URLSearchParams[];
  /** POST /api/messages/contents に送ったメッセージ ID */
  contentRequests: string[][];
  /** 削除した学習ファイル（`indexId/fileId`） */
  deleted: string[];
  learning: {
    indexId: string;
    fields: Record<string, string>;
    fileName: string;
    /** 送った学習データの本文 */
    text: string;
  }[];
}

/** 一覧・選択肢・追加学習の API を差し替え、受けたリクエストを記録する */
interface MockOptions {
  learningFails?: boolean;
  /** 回答精度の一覧（既定は FIXTURE_ACCURACY） */
  accuracy?: typeof FIXTURE_ACCURACY;
  /** ルームのメッセージ一覧（GET /api/messages?roomId=）。既定は質問と回答が 1 組のルーム */
  messages?: { id: string; parentId: string | null }[];
  /** メッセージの本文（POST /api/messages/contents）。既定は messages の各メッセージの Q・A */
  contents?: {
    messageId: string;
    status: string;
    question: string;
    answer: string;
  }[];
}

/** jsdom の File は text() を持たないため、FileReader で読む */
function readText(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsText(file);
  });
}

interface LearnedFile {
  id: string;
  indexId: string;
  createdAt: string;
  status: string;
}

function learnedFile(id: string, indexId: string): LearnedFile {
  return { id, indexId, createdAt: '2026-11-01T09:05:00', status: 'ENABLE' };
}

/** 学習ファイルの一覧・削除で、対象（評価かルーム）を見分けるキー */
function targetKey(params: URLSearchParams): string {
  const feedbackId = params.get('feedbackId');
  return feedbackId ? `feedbackId:${feedbackId}` : `roomId:${params.get('roomId')}`;
}

export function mockApis(options: MockOptions = {}): RequestLog {
  const messages = options.messages ?? [{ id: 'm1', parentId: null }];
  const contents =
    options.contents ??
    messages.map((m) => ({
      messageId: m.id,
      status: 'OK',
      question: `Q-${m.id}`,
      answer: `A-${m.id}`,
    }));
  const log: RequestLog = {
    accuracy: [],
    satisfaction: [],
    users: [],
    learning: [],
    contentRequests: [],
    deleted: [],
  };
  // 対象ごとの学習ファイル。一覧の学習先フォルダに合わせて、旧データを 1 件ずつ持たせる
  const learned = new Map<string, LearnedFile[]>([
    ['feedbackId:fb1', [learnedFile('old-fb1', 'folder-1')]],
    ['roomId:room1', [learnedFile('old-room1', 'folder-2')]],
  ]);
  // jsdom の Blob は fetch に渡すと本文が空になるため、サーバー側では読まず、送る前の FormData への追加を記録する
  const originalAppend = FormData.prototype.append;
  vi.spyOn(FormData.prototype, 'append').mockImplementation(function (
    this: FormData,
    name: string,
    value: string | Blob,
    fileName?: string,
  ) {
    pending.fields[name] = typeof value === 'string' ? value : ((value as File).name ?? '');
    if (typeof value !== 'string') pending.file = value as File;
    return Reflect.apply(
      originalAppend,
      this,
      fileName === undefined ? [name, value] : [name, value, fileName],
    );
  });
  server.use(
    http.get(mockPath(API_PATHS.ADMIN.FEEDBACK_MESSAGES.LIST), ({ request }) => {
      log.accuracy.push(new URL(request.url).searchParams);
      return HttpResponse.json(options.accuracy ?? FIXTURE_ACCURACY);
    }),
    http.get(mockPath(API_PATHS.ADMIN.FEEDBACK_ROOMS.LIST), ({ request }) => {
      log.satisfaction.push(new URL(request.url).searchParams);
      return HttpResponse.json(FIXTURE_SATISFACTION);
    }),
    http.get(mockPath(API_PATHS.ADMIN.FEEDBACK_USERS.LIST), ({ request }) => {
      log.users.push(new URL(request.url).searchParams);
      return HttpResponse.json(FIXTURE_USERS);
    }),
    http.get(mockPath(API_PATHS.ADMIN.ASSISTANTS.LIST), () =>
      HttpResponse.json({
        content: [{ id: 'a1', name: '営業アシスタント' }],
        totalElements: 1,
        number: 0,
        size: 20,
      }),
    ),
    http.get(mockPath(API_PATHS.INDEXES.LIST), () =>
      HttpResponse.json({
        content: FIXTURE_FOLDERS,
        totalElements: 2,
        number: 0,
        size: 20,
      }),
    ),
    http.get(mockPath(API_PATHS.ADMIN.USERS.LIST), () =>
      HttpResponse.json({
        content: [
          {
            id: 'uuid1',
            loginId: 'taro',
            name: '管理画面側の名前',
            role: 'USER',
          },
        ],
        totalElements: 1,
        number: 0,
        size: 5,
      }),
    ),
    http.get(mockPath(API_PATHS.MESSAGES.LIST), () =>
      HttpResponse.json({
        assistants: [],
        messages: messages.map((m) => ({
          ...m,
          roomId: 'room1',
          assistantId: null,
          isRated: false,
        })),
      }),
    ),
    // 実 API と同じく、要求したメッセージ ID の本文だけを返す
    http.post(mockPath(API_PATHS.MESSAGES.CONTENTS), async ({ request }) => {
      const { messageIds } = (await request.json()) as { messageIds: string[] };
      log.contentRequests.push(messageIds);
      return HttpResponse.json(
        contents
          .filter((c) => messageIds.includes(c.messageId))
          .map((c) => ({
            id: `c-${c.messageId}`,
            context: null,
            isRated: false,
            ...c,
          })),
      );
    }),
    http.get(mockPath(API_PATHS.INDEXES.DETAIL(':id')), ({ params }) =>
      HttpResponse.json({
        ...FIXTURE_FOLDERS.find((folder) => folder.id === params.id),
        tenantId: 't',
        description: null,
        createdAt: '2026-11-01T09:00:00',
        updatedAt: '2026-11-01T09:00:00',
      }),
    ),
    http.get(mockPath(API_PATHS.ADMIN.FEEDBACK_LEARNING_FILES.LIST), ({ request }) =>
      HttpResponse.json(learned.get(targetKey(new URL(request.url).searchParams)) ?? []),
    ),
    http.delete(
      mockPath(API_PATHS.ADMIN.FEEDBACK_LEARNING_FILES.FILE(':indexId', ':fileId')),
      ({ request, params }) => {
        const key = targetKey(new URL(request.url).searchParams);
        learned.set(key, (learned.get(key) ?? []).filter((file) => file.id !== params.fileId));
        log.deleted.push(`${String(params.indexId)}/${String(params.fileId)}`);
        return new HttpResponse(null, { status: 204 });
      },
    ),
    http.post(
      mockPath(API_PATHS.INDEXES.ADDITIONAL_LEARNING_OPERATION(':indexId', ':operationId')),
      async ({ params }) => {
        if (options.learningFails) return HttpResponse.json({ message: 'ng' }, { status: 500 });
        const { content, ...fields } = pending.fields;
        log.learning.push({
          indexId: String(params.indexId),
          fields,
          fileName: content ?? '',
          text: pending.file ? await readText(pending.file) : '',
        });
        // クラウドは学習ファイル ID が操作 ID になる
        const file = learnedFile(String(params.operationId), String(params.indexId));
        const key = targetKey(new URLSearchParams(fields));
        learned.set(key, [...(learned.get(key) ?? []), file]);
        return HttpResponse.json(file);
      },
    ),
  );
  return log;
}

afterEach(() => {
  setAuthUser(null);
  pending.fields = {};
  pending.file = null;
  useToastStore.getState().clear();
  vi.restoreAllMocks();
});

/** 学習先ダイアログで学習先フォルダを選ぶ */
export async function chooseFolder(name: string) {
  await userEvent.click(await screen.findByTestId('feedback-learning-folder-trigger'));
  await userEvent.click(await screen.findByRole('option', { name: new RegExp(name) }));
}

/** 削除対象の確認が終わって確定ボタンが押せるようになってから押す */
export async function clickConfirm() {
  const confirm = await screen.findByTestId('feedback-learning-confirm-button');
  await waitFor(() => expect(confirm).toBeEnabled());
  await userEvent.click(confirm);
}

export async function renderTab(tab: 'accuracy' | 'satisfaction' | 'count', waitFor: string) {
  setAuthUser(FIXTURE_TENANT_ADMIN);
  const result = renderApp(`/admin/feedback?tab=${tab}`);
  await screen.findByText(waitFor);
  return result;
}


export function mockCalls(requests: URLSearchParams[]): number {
  return requests.length;
}
