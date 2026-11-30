import { http, HttpResponse } from 'msw';
import { beforeEach, describe, expect, test, vi } from 'vitest';
import { server } from '@/test/setup';
import { API_PATHS } from '@/lib/constants/api-paths';
import { mockPath } from '@/mocks/utils';
import { setLibraryStreamBridge, type LibraryStreamBridge } from '@/lib/chat/library-stream-bridge';
import { useToastStore } from '@/components/shared/toast-store';
import { apiClient } from '@/lib/api-client';
import { useCreditQuotaNoticeStore } from '@/store/credit-quota-notice-store';
import { useRoomsStore } from '@/store/rooms-store';
import { useMessagesStore } from './messages-store';
import { ROOM_ID, NAW_ASSISTANT, SECURE_ASSISTANT, SECURE_NO_ENDPOINT, buildRecord, buildContent, sse, mockListAndContents, mockSendHandlers, captureTextData, state } from './messages-store-test-helpers';

describe('sendMessage', () => {
  test('送信するとストリーミングで回答が更新され、最終の内容に置き換わること', async () => {
    mockSendHandlers('m-new', [
      { type: 'text_delta', text: '回' },
      { type: 'text_delta', text: '答' },
      { type: 'message_content', data: buildContent('m-new', '回答', 'c-new') },
    ]);

    await state().sendMessage('こんにちは', undefined, ROOM_ID, [], { assistantId: NAW_ASSISTANT.id });

    expect(state().isGenerating).toBe(false);
    expect(state().messageRecords).toEqual([
      expect.objectContaining({ id: 'm-new', roomId: ROOM_ID, assistantId: NAW_ASSISTANT.id, parentId: null }),
    ]);
    const [user, assistant] = state().messages;
    expect(user).toMatchObject({ id: 'm-new', messageId: 'm-new', role: 'user', question: 'こんにちは' });
    expect(assistant).toMatchObject({ id: 'c-new', messageId: 'm-new', role: 'assistant', answer: '回答', status: 'OK' });
  });

  test('2 通目は直前のメッセージを親にして送ること', async () => {
    mockSendHandlers('m1', [{ type: 'message_content', data: buildContent('m1', 'a1', 'c1') }]);
    await state().sendMessage('1通目', undefined, ROOM_ID, [], {});
    mockSendHandlers('m2', [{ type: 'message_content', data: buildContent('m2', 'a2', 'c2') }]);
    await state().sendMessage('2通目', undefined, ROOM_ID, [], {});

    expect(state().messageRecords.map((r) => [r.id, r.parentId])).toEqual([
      ['m1', null],
      ['m2', 'm1'],
    ]);
  });

  test('作成 API の本文に tools・テンプレート・ライブラリ生成を載せること', async () => {
    let createBody: Record<string, unknown> | null = null;
    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CREATE), async ({ request }) => {
        createBody = (await request.json()) as Record<string, unknown>;
        return HttpResponse.text('m1');
      }),
      http.post(mockPath(API_PATHS.MESSAGES.CONTENT), () =>
        sse([{ type: 'message_content', data: buildContent('m1', 'a', 'c1') }]),
      ),
    );

    await state().sendMessage('調べて', undefined, ROOM_ID, [], {
      assistantId: NAW_ASSISTANT.id,
      useWebSearch: true,
      additionalPrompt: 'テンプレート',
      createLibrary: true,
    });

    expect(createBody).toMatchObject({
      roomId: ROOM_ID,
      assistantId: NAW_ASSISTANT.id,
      messageText: '調べて',
      tools: [{ name: 'web_search' }],
      promptTemplateContent: 'テンプレート',
      isCreateLibrary: true,
    });
  });

  test('空の入力で添付も無ければ何もしないこと', async () => {
    await state().sendMessage('  ', undefined, ROOM_ID, []);
    expect(state().messages).toEqual([]);
  });

  test('作成 API が失敗したら assistant を ERROR にして、生成中を解除すること', async () => {
    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CREATE), () => new HttpResponse(null, { status: 500 })),
    );
    vi.spyOn(console, 'error').mockImplementation(() => undefined);

    await state().sendMessage('こんにちは', undefined, ROOM_ID, []);

    expect(state().isGenerating).toBe(false);
    expect(state().messages.find((m) => m.role === 'assistant')?.status).toBe('ERROR');
  });

  test('SSE が message_content なしで終わったら assistant を ERROR にすること', async () => {
    mockSendHandlers('m1', [{ type: 'text_delta', text: 'a' }]);
    vi.spyOn(console, 'error').mockImplementation(() => undefined);

    await state().sendMessage('こんにちは', undefined, ROOM_ID, []);

    expect(state().messages.find((m) => m.role === 'assistant')?.status).toBe('ERROR');
  });

  test('最初のメッセージで仮のルーム名を、メッセージ内容から作った名前に変えること', async () => {
    useRoomsStore.setState({
      allRooms: [{ id: ROOM_ID, name: '', isPinned: false, category: 'chat' }],
    });
    let renameBody: unknown = null;
    server.use(
      http.patch(mockPath(API_PATHS.ROOMS.RENAME(':roomId')), async ({ request }) => {
        renameBody = await request.json();
        return HttpResponse.json({
          id: ROOM_ID, name: 'こんにちは', pinned: false, createdAt: '', updatedAt: '',
          tenantId: 't', userId: 'u', rating: null, shareUrl: null,
        });
      }),
    );
    mockSendHandlers('m1', [{ type: 'message_content', data: buildContent('m1', 'a', 'c1') }]);

    await state().sendMessage('こんにちは', undefined, ROOM_ID, []);
    await vi.waitFor(() => expect(renameBody).toEqual({ name: 'こんにちは' }));
    await vi.waitFor(() =>
      expect(useRoomsStore.getState().allRooms[0].name).toBe('こんにちは'),
    );
  });

  test('reasoning_delta を見出しごとのセクションにして反映すること', async () => {
    mockSendHandlers('m1', [
      { type: 'reasoning_delta', text: '**調べる**\n\n詳細' },
      { type: 'message_content', data: buildContent('m1', 'a', 'c1') },
    ]);
    const seen: (string | undefined)[] = [];
    const unsubscribe = useMessagesStore.subscribe((s) => {
      seen.push(s.messages.find((m) => m.role === 'assistant')?.reasoning?.sections[0]?.summary);
    });

    await state().sendMessage('q', undefined, ROOM_ID, []);
    unsubscribe();

    expect(seen).toContain('調べる');
  });

  test('ライブラリ生成中はビューワーの窓口へタイトルと本文を流し、最後に終了を知らせること', async () => {
    const calls: string[] = [];
    const bridge: LibraryStreamBridge = {
      beginLibraryStream: () => {
        calls.push('begin');
        return 7;
      },
      appendLibraryTitleDelta: (token, text) => calls.push(`title:${token}:${text}`),
      appendLibraryContentDelta: (token, text) => calls.push(`content:${token}:${text}`),
      abortLibraryStream: () => {
        calls.push('abort');
      },
      endLibraryStream: (token, roomId) => {
        calls.push(`end:${token}:${roomId}`);
      },
    };
    setLibraryStreamBridge(bridge);
    mockSendHandlers('m1', [
      { type: 'library_title_delta', text: '題' },
      { type: 'library_content_delta', text: '本文' },
      { type: 'message_content', data: buildContent('m1', 'a', 'c1') },
    ]);

    await state().sendMessage('まとめて', undefined, ROOM_ID, [], { createLibrary: true });

    expect(calls).toEqual(['begin', 'title:7:題', 'content:7:本文', `end:7:${ROOM_ID}`]);
  });

  test('SECURE アシスタントの接続情報が不正なら、トーストを出して assistant を ERROR にすること', async () => {
    useMessagesStore.setState({ assistants: [SECURE_NO_ENDPOINT] });
    server.use(http.post(mockPath(API_PATHS.MESSAGES.CREATE), () => HttpResponse.text('m1')));

    await state().sendMessage('q', undefined, ROOM_ID, [], { assistantId: SECURE_NO_ENDPOINT.id });

    expect(state().messages.find((m) => m.role === 'assistant')?.status).toBe('ERROR');
    expect(useToastStore.getState().toasts.map((t) => t.message)).toEqual([
      'CHAT.MESSAGES.LOCAL_ENDPOINT_INVALID',
    ]);
  });

  test('SECURE アシスタントはトークン付きの textData をローカルサーバーへ送ること', async () => {
    useMessagesStore.setState({ assistants: [SECURE_ASSISTANT] });
    sessionStorage.setItem('TENANT_ID', 'tenant-1');
    const readSent = captureTextData();
    let tenantHeader: string | null = 'unset';
    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CREATE), () => HttpResponse.text('m1')),
      http.get(mockPath(API_PATHS.AUTH.SESSION), () => HttpResponse.json({ token: 'waha-token' })),
      http.post('https://local.test/api/messages/content', async ({ request }) => {
        tenantHeader = request.headers.get('x-tenant-id');
        return sse([{ type: 'message_content', data: buildContent('m1', 'ローカル', 'c1') }]);
      }),
    );

    await state().sendMessage('q', undefined, ROOM_ID, [], { assistantId: SECURE_ASSISTANT.id });

    expect(await readSent()).toMatchObject({ assistantId: 'm-1', accessToken: 'waha-token', tenantId: 'tenant-1' });
    expect(tenantHeader).toBeNull();
    expect(state().messages.find((m) => m.role === 'assistant')?.answer).toBe('ローカル');
  });

  test('SECURE でトークンが取れなければ LOCAL_FETCH_FAILED のトーストを出すこと', async () => {
    useMessagesStore.setState({ assistants: [SECURE_ASSISTANT] });
    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CREATE), () => HttpResponse.text('m1')),
      http.get(mockPath(API_PATHS.AUTH.SESSION), () => HttpResponse.json({ id: 'u' })),
    );

    await state().sendMessage('q', undefined, ROOM_ID, [], { assistantId: SECURE_ASSISTANT.id });

    expect(useToastStore.getState().toasts.map((t) => t.message)).toEqual([
      'CHAT.MESSAGES.LOCAL_FETCH_FAILED',
    ]);
  });

  test('includeHistory のアシスタントには、これまでのやり取りを historyMessages で送ること', async () => {
    useMessagesStore.setState({
      assistants: [{ ...NAW_ASSISTANT, includeHistory: true }],
      messageRecords: [buildRecord('m1', null)],
      messages: [
        { id: 'm1', messageId: 'm1', role: 'user', status: 'COMPLETE', question: '前の質問', answer: '', context: '', isRated: false },
        { id: 'c1', messageId: 'm1', role: 'assistant', status: 'OK', question: '', answer: '前の回答', context: '', isRated: false },
      ],
    });
    const readSent = captureTextData();
    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CREATE), () => HttpResponse.text('m2')),
      http.post(mockPath(API_PATHS.MESSAGES.CONTENT), async () => {
        return sse([{ type: 'message_content', data: buildContent('m2', 'a', 'c2') }]);
      }),
    );

    await state().sendMessage('次の質問', undefined, ROOM_ID, [], { assistantId: NAW_ASSISTANT.id });

    expect(await readSent()).toMatchObject({
      historyMessages: [
        { type: 'USER', content: '前の質問', attachmentsCount: 0 },
        { type: 'ASSISTANT', content: '前の回答', attachmentsCount: 0 },
      ],
    });
  });
});


describe('再生成', () => {
  async function loadOneTurn() {
    mockListAndContents(
      { assistants: [NAW_ASSISTANT], messages: [buildRecord('m1', null)] },
      [buildContent('m1', '古い回答', 'c1')],
    );
    await state().loadMessagesForRoom(ROOM_ID);
  }

  test('同じ messageContentId で再送して回答を置き換えること', async () => {
    await loadOneTurn();
    const readSent = captureTextData();
    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CONTENT), async () => {
        return sse([
          { type: 'text_delta', text: '新しい' },
          { type: 'message_content', data: buildContent('m1', '新しい回答', 'c1') },
        ]);
      }),
    );

    await state().regenerateMessage('c1');

    expect(await readSent()).toMatchObject({ messageId: 'm1', messageContentId: 'c1', userInput: '質問-m1' });
    expect(state().messages.find((m) => m.id === 'c1')?.answer).toBe('新しい回答');
  });

  test('web 検索で再回答すると tools に web_search だけを付けること', async () => {
    await loadOneTurn();
    const readSent = captureTextData();
    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CONTENT), async () => {
        return sse([{ type: 'message_content', data: buildContent('m1', 'a', 'c1') }]);
      }),
    );

    await state().webSearchRetryMessage('c1');

    expect(await readSent()).toMatchObject({ tools: [{ name: 'web_search' }] });
  });

  test('失敗したら回答を ERROR にすること', async () => {
    await loadOneTurn();
    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CONTENT), () => new HttpResponse(null, { status: 500 })),
    );
    vi.spyOn(console, 'error').mockImplementation(() => undefined);

    await state().retryMessage('c1');

    expect(state().messages.find((m) => m.id === 'c1')?.status).toBe('ERROR');
    expect(state().isGenerating).toBe(false);
  });

  test('対象が無ければ何もしないこと', async () => {
    await state().regenerateMessage('unknown');
    expect(state().isGenerating).toBe(false);
  });
});


describe('クレジット上限での拒否', () => {
  const QUOTA_EXCEEDED = 429;

  function exceeded() {
    return useCreditQuotaNoticeStore.getState().exceeded;
  }

  async function loadOneTurn() {
    mockListAndContents(
      { assistants: [NAW_ASSISTANT], messages: [buildRecord('m1', null)] },
      [buildContent('m1', '元の回答', 'c1')],
    );
    await state().loadMessagesForRoom(ROOM_ID);
  }

  beforeEach(() => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
  });

  test('回答生成が 429 で拒否されたら上限到達のお知らせを出し、assistant を ERROR にすること', async () => {
    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CREATE), () => HttpResponse.text('m-new')),
      http.post(mockPath(API_PATHS.MESSAGES.CONTENT), () => new HttpResponse(null, { status: QUOTA_EXCEEDED })),
    );

    await state().sendMessage('こんにちは', undefined, ROOM_ID, []);

    expect(exceeded()).toBe(true);
    expect(state().messages.find((m) => m.role === 'assistant')?.status).toBe('ERROR');
    expect(useToastStore.getState().toasts).toEqual([]);
  });

  test('メッセージ作成が 429 で拒否されたらお知らせを出し、作成は 429 の共通トーストを抑止して送ること', async () => {
    const post = vi.spyOn(apiClient, 'post');
    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CREATE), () => new HttpResponse(null, { status: QUOTA_EXCEEDED })),
    );

    await state().sendMessage('こんにちは', undefined, ROOM_ID, []);

    expect(exceeded()).toBe(true);
    expect(post).toHaveBeenCalledWith(
      API_PATHS.MESSAGES.CREATE,
      expect.anything(),
      expect.objectContaining({ skipGlobalErrorToastStatuses: [QUOTA_EXCEEDED] }),
    );
  });

  test('上限以外の失敗ではお知らせを出さず、出ているお知らせも消さないこと', async () => {
    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CREATE), () => new HttpResponse(null, { status: 500 })),
    );

    await state().sendMessage('こんにちは', undefined, ROOM_ID, []);
    expect(exceeded()).toBe(false);

    useCreditQuotaNoticeStore.setState({ exceeded: true });
    await state().sendMessage('もう一度', undefined, ROOM_ID, []);
    expect(exceeded()).toBe(true);
  });

  test('次の送信が受け付けられたらお知らせを消すこと', async () => {
    useCreditQuotaNoticeStore.setState({ exceeded: true });
    mockSendHandlers('m-new', [{ type: 'message_content', data: buildContent('m-new', '回答', 'c-new') }]);

    await state().sendMessage('こんにちは', undefined, ROOM_ID, []);

    expect(exceeded()).toBe(false);
  });

  test('編集が 429 で拒否されたらお知らせを出し、編集前の状態に戻すこと', async () => {
    await loadOneTurn();
    const before = state().messages;
    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CREATE), () => new HttpResponse(null, { status: QUOTA_EXCEEDED })),
    );

    await state().editMessage('m1', '編集後の質問', ROOM_ID);

    expect(exceeded()).toBe(true);
    expect(state().messages).toEqual(before);
  });

  test('再生成が 429 で拒否されたらお知らせを出し、受け付けられたら消すこと', async () => {
    await loadOneTurn();
    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CONTENT), () => new HttpResponse(null, { status: QUOTA_EXCEEDED })),
    );

    await state().regenerateMessage('c1');
    expect(exceeded()).toBe(true);
    expect(state().messages.find((m) => m.id === 'c1')?.status).toBe('ERROR');

    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CONTENT), () =>
        sse([{ type: 'message_content', data: buildContent('m1', '新しい回答', 'c1') }]),
      ),
    );
    await state().retryMessage('c1');
    expect(exceeded()).toBe(false);
  });

  test('ローカルサーバーの 429 ではお知らせを出さないこと', async () => {
    useMessagesStore.setState({ assistants: [SECURE_ASSISTANT] });
    let localCalled = false;
    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CREATE), () => HttpResponse.text('m-new')),
      http.get(mockPath(API_PATHS.AUTH.SESSION), () => HttpResponse.json({ token: 'waha-token' })),
      http.post('https://local.test/api/messages/content', () => {
        localCalled = true;
        return new HttpResponse(null, { status: QUOTA_EXCEEDED });
      }),
    );

    await state().sendMessage('こんにちは', undefined, ROOM_ID, [], { assistantId: SECURE_ASSISTANT.id });

    expect(localCalled).toBe(true);
    expect(exceeded()).toBe(false);
    expect(state().messages.find((m) => m.role === 'assistant')?.status).toBe('ERROR');
  });
});
