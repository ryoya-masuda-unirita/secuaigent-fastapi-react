import { http, HttpResponse } from 'msw';
import i18next from 'i18next';
import { afterEach, beforeAll, beforeEach, vi } from 'vitest';
import { server } from '@/test/setup';
import { API_PATHS } from '@/lib/constants/api-paths';
import { mockPath } from '@/mocks/utils';
import { setLibraryStreamBridge } from '@/lib/chat/library-stream-bridge';
import { useToastStore } from '@/components/shared/toast-store';
import { useCreditQuotaNoticeStore } from '@/store/credit-quota-notice-store';
import { useRoomsStore } from '@/store/rooms-store';
import type { MessageContentApiItem, MessageListApiItem, MessageListAssistant, MessagesListApiResponse } from '@/types/chat/message-api.type';
import { useMessagesStore } from './messages-store';

export const ROOM_ID = 'room-1';
export const NAW_ASSISTANT: MessageListAssistant = {
  id: 'asst-naw',
  type: 'SAAS_CHAT',
  endpoints: [{ type: 'AZURE_OPENAI_CHAT', destination: 'https://azure.example.com/', apiKey: '' }],
};
export const SECURE_ASSISTANT: MessageListAssistant = {
  id: 'asst-secure',
  type: 'SECURE',
  endpoints: [{ type: 'LOCAL_SERVER', destination: 'https://local.test/', apiKey: 'local-key', model: 'm-1' }],
};
export const SECURE_NO_ENDPOINT: MessageListAssistant = { id: 'asst-bad', type: 'SECURE', endpoints: [] };

export function buildRecord(id: string, parentId: string | null, assistantId = NAW_ASSISTANT.id): MessageListApiItem {
  return { id, roomId: ROOM_ID, assistantId, parentId, isRated: false };
}

export function buildContent(messageId: string, answer: string, contentId = `c-${messageId}`): MessageContentApiItem {
  return {
    id: contentId,
    messageId,
    status: 'OK',
    question: `質問-${messageId}`,
    answer,
    context: null,
    attachmentFiles: [],
    referencePaths: null,
    isRated: false,
  };
}

export function sse(events: unknown[]): Response {
  const body = events.map((e) => `data:${JSON.stringify(e)}\n\n`).join('');
  return new HttpResponse(body, { headers: { 'Content-Type': 'text/event-stream' } });
}

export function mockListAndContents(list: MessagesListApiResponse, contents: MessageContentApiItem[]) {
  server.use(
    http.get(mockPath(API_PATHS.MESSAGES.LIST), () => HttpResponse.json(list)),
    http.post(mockPath(API_PATHS.MESSAGES.CONTENTS), () => HttpResponse.json(contents)),
  );
}

/** 送信（作成 → SSE）の応答。作成された ID を返す */
export function mockSendHandlers(createdId: string, streamEvents: unknown[]) {
  server.use(
    http.post(mockPath(API_PATHS.MESSAGES.CREATE), () => HttpResponse.text(createdId)),
    http.post(mockPath(API_PATHS.MESSAGES.CONTENT), () => sse(streamEvents)),
  );
}

/**
 * 送信した textData（JSON）を取り出す。jsdom の Blob は fetch に渡すと本文が空になるため、
 * FormData.append に渡された Blob を直接読む。
 */
export function captureTextData() {
  let blob: Blob | null = null;
  const original = FormData.prototype.append;
  vi.spyOn(FormData.prototype, 'append').mockImplementation(function (
    this: FormData,
    ...args: Parameters<FormData['append']>
  ) {
    if (args[0] === 'textData') blob = args[1] as Blob;
    return original.apply(this, args);
  });
  return async (): Promise<Record<string, unknown>> =>
    JSON.parse(await blob!.text()) as Record<string, unknown>;
}

export function state() {
  return useMessagesStore.getState();
}

beforeAll(async () => {
  // 辞書を読み込まず、t() がキーをそのまま返すようにする
  await i18next.init({ lng: 'cimode' });
});

afterEach(() => {
  vi.restoreAllMocks();
});

beforeEach(() => {
  state().clearMessages();
  // 送信時にアシスタント情報が無いと一覧を取りに行くため、通常は取得済みの状態から始める
  useMessagesStore.setState({ assistantCatalog: [], assistants: [NAW_ASSISTANT] });
  useRoomsStore.getState().reset();
  useToastStore.getState().clear();
  useCreditQuotaNoticeStore.getState().clear();
  setLibraryStreamBridge(null);
});

