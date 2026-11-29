import { http, HttpResponse } from 'msw';
import { beforeEach, describe, expect, test } from 'vitest';
import { ApiError, persistTenantId } from '@/lib/api-client';
import { API_PATHS } from '@/lib/constants/api-paths';
import { mockPath } from '@/mocks/utils';
import { server } from '@/test/setup';
import type { MessageContentApiItem } from '@/types/chat/message-api.type';
import {
  CloudSourceError,
  fetchAccuracyLocalContent,
  isCloudAllowed,
  requireCloudContents,
} from './feedback-learning-source';
import { RoomLearningError } from './room-learning-contents';

function content(messageId: string, overrides: Partial<MessageContentApiItem> = {}) {
  return {
    id: `c-${messageId}`,
    messageId,
    status: 'OK',
    question: 'Q',
    answer: 'A',
    context: null,
    isRated: false,
    ...overrides,
  } as MessageContentApiItem;
}

describe('requireCloudContents', () => {
  test('全 ID に正常な原文が 1 件ずつ対応すれば、ID の順で返すこと', () => {
    const result = requireCloudContents(['m2', 'm1'], [content('m1'), content('m2')]);
    expect(result.map((item) => item.messageId)).toEqual(['m2', 'm1']);
  });

  test.each([
    ['原文が足りない', ['m1', 'm2'], [content('m1')]],
    ['同じ ID の原文が 2 件ある', ['m1'], [content('m1'), content('m1')]],
    ['対象外の ID の原文が混ざる', ['m1'], [content('m9')]],
    ['対象が 0 件', [], []],
  ])('%s場合は、通常の回答と確認できないとして断ること', (_label, ids, contents) => {
    expect(() => requireCloudContents(ids, contents)).toThrow(
      expect.objectContaining({ reason: 'unconfirmed' }),
    );
  });

  test.each([
    ['生成に失敗している', content('m1', { status: 'ERROR' })],
    ['回答が空', content('m1', { answer: '' })],
  ])('ID は一致したが%s場合は、内容を取り出せないとして断ること', (_label, item) => {
    expect(() => requireCloudContents(['m1'], [item])).toThrow(
      expect.objectContaining({ reason: 'missing' }),
    );
  });
});

describe('isCloudAllowed', () => {
  test('returns true on success, false for unsendable reasons, and rethrows fetch failures', async () => {
    /** 確認が通れば true、送れない理由では false を返し、通信の失敗は投げること */
    await expect(isCloudAllowed(() => Promise.resolve())).resolves.toBe(true);
    await expect(
      isCloudAllowed(() => Promise.reject(new CloudSourceError('unconfirmed', 'x'))),
    ).resolves.toBe(false);
    await expect(
      isCloudAllowed(() => Promise.reject(new RoomLearningError('empty', 'x'))),
    ).resolves.toBe(false);
    await expect(isCloudAllowed(() => Promise.reject(new Error('network')))).rejects.toThrow(
      'network',
    );
  });
});

const LOCAL_SERVER = { url: 'http://local-server.test/secuaigent', authKey: 'local-key' };
const LOCAL_CONTENTS_URL = 'http://local-server.test/secuaigent/api/messages/contents';

interface ContentsRequest {
  where: 'server' | 'local';
  messageIds: string[];
  authKey: string | null;
}

/** 管理サーバー・ローカル用サーバーの本文取得を差し替え、受けたリクエストを記録する */
function mockContents(
  reply: MessageContentApiItem[] | number,
): ContentsRequest[] {
  const requests: ContentsRequest[] = [];
  const handle = async ({ request }: { request: Request }) => {
    const { messageIds } = (await request.json()) as { messageIds: string[] };
    requests.push({
      // 管理サーバー用のパターンはローカル用サーバーの URL にも一致するため、URL で見分ける
      where: request.url === LOCAL_CONTENTS_URL ? 'local' : 'server',
      messageIds,
      authKey: request.headers.get('X-Server-Auth-Key'),
    });
    return typeof reply === 'number'
      ? HttpResponse.json({ message: 'ng' }, { status: reply })
      : HttpResponse.json(reply);
  };
  server.use(
    http.post(LOCAL_CONTENTS_URL, handle),
    http.post(mockPath(API_PATHS.MESSAGES.CONTENTS), handle),
  );
  return requests;
}

describe('fetchAccuracyLocalContent', () => {
  beforeEach(() => {
    persistTenantId('test-tenant');
  });

  test('fetches the secure original from the source local server', async () => {
    /** 一覧に本文の無い評価は、回答元のローカル用サーバーから評価した 1 件だけを取ること（NAW-1462 BF-04） */
    const requests = mockContents([content('m1', { question: '原文Q', answer: '原文A' })]);

    const result = await fetchAccuracyLocalContent({
      messageId: 'm1',
      hasServerContent: false,
      localServer: LOCAL_SERVER,
    });

    expect(result).toMatchObject({ question: '原文Q', answer: '原文A' });
    expect(requests).toEqual([{ where: 'local', messageIds: ['m1'], authKey: 'local-key' }]);
  });

  test('fetches the original from the management server when the list has the content', async () => {
    /** 一覧に管理サーバー側の本文がある評価は、管理サーバーから原文を取ること */
    const requests = mockContents([content('m1')]);

    await fetchAccuracyLocalContent({ messageId: 'm1', hasServerContent: true });

    expect(requests.map((request) => request.where)).toEqual(['server']);
  });

  test('does not fetch when the source server is unknown', async () => {
    /** 回答元の接続先が分からなければ照会せず、内容を取り出せない理由で断ること */
    const requests = mockContents([content('m1')]);

    await expect(
      fetchAccuracyLocalContent({ messageId: 'm1', hasServerContent: false }),
    ).rejects.toMatchObject({ reason: 'missing' });
    expect(requests).toEqual([]);
  });

  test.each([
    ['ID が違う', [content('other')]],
    ['生成に失敗している', [content('m1', { status: 'ERROR' })]],
    ['回答が空', [content('m1', { answer: '  ' })]],
    ['応答が 0 件', []],
  ])('rejects an unusable original: %s', async (_label, reply) => {
    /** ID 不一致・異常終了・本文欠損では、内容を取り出せない理由で断ること */
    mockContents(reply as MessageContentApiItem[]);

    await expect(
      fetchAccuracyLocalContent({
        messageId: 'm1',
        hasServerContent: false,
        localServer: LOCAL_SERVER,
      }),
    ).rejects.toBeInstanceOf(CloudSourceError);
  });

  test('passes the fetch failure through as ApiError', async () => {
    /** 取得通信の失敗は ApiError のまま返すこと（共通の追加処理で登録前の失敗に包む） */
    mockContents(503);

    await expect(
      fetchAccuracyLocalContent({
        messageId: 'm1',
        hasServerContent: false,
        localServer: LOCAL_SERVER,
      }),
    ).rejects.toBeInstanceOf(ApiError);
  });
});
