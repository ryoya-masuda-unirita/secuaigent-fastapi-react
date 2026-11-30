import { http, HttpResponse } from 'msw';
import { describe, expect, test } from 'vitest';
import { server } from '@/test/setup';
import { API_PATHS } from '@/lib/constants/api-paths';
import { mockPath } from '@/mocks/utils';
import { useToastStore } from '@/components/shared/toast-store';
import { ROOM_ID, NAW_ASSISTANT, SECURE_ASSISTANT, buildRecord, buildContent, mockListAndContents, state } from './messages-store-test-helpers';

describe('loadMessagesForRoom', () => {
  test('メッセージ一覧と本文を取得して user / assistant のメッセージにすること', async () => {
    mockListAndContents(
      { assistants: [NAW_ASSISTANT], messages: [buildRecord('m1', null)] },
      [buildContent('m1', '回答1')],
    );

    await state().loadMessagesForRoom(ROOM_ID, true);

    expect(state().isLoading).toBe(false);
    expect(state().loadError).toBeNull();
    expect(state().messageRecords).toHaveLength(1);
    expect(state().messages.map((m) => [m.role, m.question || m.answer])).toEqual([
      ['user', '質問-m1'],
      ['assistant', '回答1'],
    ]);
  });

  test('メッセージが無ければ空になること', async () => {
    mockListAndContents({ assistants: [], messages: [] }, []);
    await state().loadMessagesForRoom(ROOM_ID);
    expect(state().messages).toEqual([]);
    expect(state().loadError).toBeNull();
  });

  test('403 のときは forbidden、それ以外は general になること', async () => {
    server.use(
      http.get(mockPath(API_PATHS.MESSAGES.LIST), () => new HttpResponse(null, { status: 403 })),
    );
    await state().loadMessagesForRoom(ROOM_ID);
    expect(state().loadError).toBe('forbidden');

    server.use(
      http.get(mockPath(API_PATHS.MESSAGES.LIST), () => new HttpResponse(null, { status: 500 })),
    );
    await state().loadMessagesForRoom(ROOM_ID);
    expect(state().loadError).toBe('general');
  });

  test('本文の取得に失敗したメッセージは ERROR にして、取得失敗のトーストで知らせること', async () => {
    server.use(
      http.get(mockPath(API_PATHS.MESSAGES.LIST), () =>
        HttpResponse.json({ assistants: [NAW_ASSISTANT], messages: [buildRecord('m1', null)] }),
      ),
      http.post(mockPath(API_PATHS.MESSAGES.CONTENTS), () => new HttpResponse(null, { status: 500 })),
    );

    await state().loadMessagesForRoom(ROOM_ID);

    expect(state().messages.find((m) => m.role === 'assistant')?.status).toBe('ERROR');
    expect(useToastStore.getState().toasts.map((t) => t.message)).toEqual([
      'CHAT.MESSAGES.LOCAL_FETCH_FAILED',
    ]);
  });

  test('SECURE のメッセージはローカルサーバーから本文を取得すること', async () => {
    let authKey: string | null = null;
    server.use(
      http.get(mockPath(API_PATHS.MESSAGES.LIST), () =>
        HttpResponse.json({
          assistants: [SECURE_ASSISTANT],
          messages: [buildRecord('m1', null, SECURE_ASSISTANT.id)],
        }),
      ),
      http.post('https://local.test/api/messages/contents', ({ request }) => {
        authKey = request.headers.get('x-server-auth-key');
        return HttpResponse.json([buildContent('m1', 'ローカル回答')]);
      }),
    );

    await state().loadMessagesForRoom(ROOM_ID);

    expect(authKey).toBe('local-key');
    expect(state().messages.find((m) => m.role === 'assistant')?.answer).toBe('ローカル回答');
  });
});


describe('deleteMessage / rateMessage', () => {
describe('古い読み込みの応答', () => {
  test('ルームを切り替えたあとに届いた前のルームの応答は捨てること', async () => {
    let releaseSlow: () => void = () => undefined;
    const slow = new Promise<void>((resolve) => {
      releaseSlow = resolve;
    });
    server.use(
      http.get(mockPath(API_PATHS.MESSAGES.LIST), async ({ request }) => {
        const roomId = new URL(request.url).searchParams.get('roomId');
        if (roomId === 'room-a') await slow;
        return HttpResponse.json({
          assistants: [NAW_ASSISTANT],
          messages: [buildRecord(roomId === 'room-a' ? 'ma' : 'mb', null)],
        });
      }),
      http.post(mockPath(API_PATHS.MESSAGES.CONTENTS), async ({ request }) => {
        const body = (await request.json()) as { messageIds: string[] };
        return HttpResponse.json(body.messageIds.map((id) => buildContent(id, `回答-${id}`)));
      }),
    );

    const loadingA = state().loadMessagesForRoom('room-a', true);
    await state().loadMessagesForRoom('room-b', true);
    releaseSlow();
    await loadingA;

    expect(state().messageRecords.map((r) => r.id)).toEqual(['mb']);
    expect(state().isLoading).toBe(false);
  });
});
});
