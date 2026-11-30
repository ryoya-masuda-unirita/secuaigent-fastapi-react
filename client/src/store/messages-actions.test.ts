import { http, HttpResponse } from 'msw';
import { describe, expect, test, vi } from 'vitest';
import { renderHook } from '@testing-library/react';
import { server } from '@/test/setup';
import { API_PATHS } from '@/lib/constants/api-paths';
import { mockPath } from '@/mocks/utils';
import { useMessagesStore, useVersionInfoByMessageId, useVisibleMessages } from './messages-store';
import { ROOM_ID, NAW_ASSISTANT, buildRecord, buildContent, mockListAndContents, mockSendHandlers, state } from './messages-store-test-helpers';

describe('editMessage とバージョン切り替え', () => {
  async function loadOneTurn() {
    mockListAndContents(
      { assistants: [NAW_ASSISTANT], messages: [buildRecord('m1', null)] },
      [buildContent('m1', '元の回答', 'c1')],
    );
    await state().loadMessagesForRoom(ROOM_ID);
  }

  test('編集すると同じ親の新しい版が増え、それが表示されること', async () => {
    await loadOneTurn();
    mockSendHandlers('m2', [{ type: 'message_content', data: buildContent('m2', '編集後の回答', 'c2') }]);

    await state().editMessage('m1', '編集後の質問', ROOM_ID);

    expect(state().messageRecords.map((r) => [r.id, r.parentId])).toEqual([
      ['m1', null],
      ['m2', null],
    ]);
    const { result } = renderHook(() => useVisibleMessages());
    expect(result.current.map((m) => m.question || m.answer)).toEqual(['編集後の質問', '編集後の回答']);
  });

  test('prev / next で版を切り替えられ、端では動かないこと', async () => {
    await loadOneTurn();
    mockSendHandlers('m2', [{ type: 'message_content', data: buildContent('m2', '編集後', 'c2') }]);
    await state().editMessage('m1', '編集後の質問', ROOM_ID);
    const versionInfo = renderHook(() => useVersionInfoByMessageId());
    const visible = renderHook(() => useVisibleMessages());
    const groupKey = '__root__';

    expect(versionInfo.result.current.get('m2')).toMatchObject({ current: 2, total: 2, canPrev: true, canNext: false });

    state().switchVersion(groupKey, 'next');
    expect(state().activeVersionIndex.get(groupKey)).toBe(1);

    state().switchVersion(groupKey, 'prev');
    versionInfo.rerender();
    visible.rerender();
    expect(state().activeVersionIndex.get(groupKey)).toBe(0);
    expect(visible.result.current.map((m) => m.answer || m.question)).toEqual(['質問-m1', '元の回答']);
    expect(versionInfo.result.current.get('m1')).toMatchObject({ current: 1, total: 2 });
  });

  test('編集の送信に失敗したら、編集前の状態に戻すこと', async () => {
    await loadOneTurn();
    const before = { messages: state().messages, records: state().messageRecords };
    server.use(
      http.post(mockPath(API_PATHS.MESSAGES.CREATE), () => new HttpResponse(null, { status: 500 })),
    );
    vi.spyOn(console, 'error').mockImplementation(() => undefined);

    await state().editMessage('m1', '編集後の質問', ROOM_ID);

    expect(state().messages).toEqual(before.messages);
    expect(state().messageRecords).toEqual(before.records);
    expect(state().isGenerating).toBe(false);
  });

  test('assistant のメッセージや空の本文は編集しないこと', async () => {
    await loadOneTurn();
    await state().editMessage('c1', 'x', ROOM_ID);
    await state().editMessage('m1', '  ', ROOM_ID);
    expect(state().messageRecords).toHaveLength(1);
  });
});


describe('deleteMessage / rateMessage', () => {
  test('削除すると配下のメッセージも消え、版の位置を直すこと', async () => {
    mockListAndContents(
      {
        assistants: [NAW_ASSISTANT],
        messages: [buildRecord('m1', null), buildRecord('m2', 'm1'), buildRecord('m3', null)],
      },
      [buildContent('m1', 'a1', 'c1'), buildContent('m2', 'a2', 'c2'), buildContent('m3', 'a3', 'c3')],
    );
    await state().loadMessagesForRoom(ROOM_ID);
    server.use(http.delete(mockPath(API_PATHS.MESSAGES.DETAIL(':id')), () => new HttpResponse(null, { status: 204 })));

    await state().deleteMessage('m1');

    expect(state().messageRecords.map((r) => r.id)).toEqual(['m3']);
    expect(state().messages.every((m) => m.messageId === 'm3')).toBe(true);
    expect(state().activeVersionIndex.size).toBe(0);
  });

  test('削除に失敗したらエラーを投げ、メッセージはそのままにすること', async () => {
    mockListAndContents({ assistants: [NAW_ASSISTANT], messages: [buildRecord('m1', null)] }, [buildContent('m1', 'a')]);
    await state().loadMessagesForRoom(ROOM_ID);
    server.use(http.delete(mockPath(API_PATHS.MESSAGES.DETAIL(':id')), () => new HttpResponse(null, { status: 500 })));
    vi.spyOn(console, 'error').mockImplementation(() => undefined);

    await expect(state().deleteMessage('m1')).rejects.toMatchObject({ status: 500 });
    expect(state().messageRecords).toHaveLength(1);
  });

  test('評価すると先に画面へ反映し、失敗したら元に戻すこと', async () => {
    mockListAndContents({ assistants: [NAW_ASSISTANT], messages: [buildRecord('m1', null)] }, [buildContent('m1', 'a')]);
    await state().loadMessagesForRoom(ROOM_ID);

    server.use(http.post(mockPath(API_PATHS.MESSAGES.FEEDBACK(':id')), () => new HttpResponse(null, { status: 204 })));
    await state().rateMessage('m1', 'GOOD');
    expect(state().messages.every((m) => m.isRated && m.rating === 'GOOD')).toBe(true);
    expect(state().messageRecords[0]).toMatchObject({ isRated: true, rating: 'GOOD' });

    useMessagesStore.getState().clearMessages();
    await state().loadMessagesForRoom(ROOM_ID);
    server.use(http.post(mockPath(API_PATHS.MESSAGES.FEEDBACK(':id')), () => new HttpResponse(null, { status: 500 })));
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    await expect(state().rateMessage('m1', 'BAD')).rejects.toMatchObject({ status: 500 });
    expect(state().messageRecords[0].isRated).toBe(false);
  });
});
