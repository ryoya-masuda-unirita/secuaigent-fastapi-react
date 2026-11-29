import { describe, expect, test } from 'vitest';
import type { MessageContentApiItem } from '@/types/chat/message-api.type';
import { CloudSourceError, isCloudAllowed, requireCloudContents } from './feedback-learning-source';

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
  test('確認が通れば true、送れない理由や通信の失敗では false を返すこと', async () => {
    await expect(isCloudAllowed(() => Promise.resolve())).resolves.toBe(true);
    await expect(
      isCloudAllowed(() => Promise.reject(new CloudSourceError('unconfirmed', 'x'))),
    ).resolves.toBe(false);
    await expect(isCloudAllowed(() => Promise.reject(new Error('network')))).resolves.toBe(false);
  });
});
