import { describe, expect, test } from 'vitest';
import {
  applyLocalLibraryTitles,
  isLibraryTitleStoredLocally,
  isSavableLibraryTitle,
  LOCAL_LIBRARY_TITLE_MARKER,
  planLocalLibraryTitleRequests,
  uniqueLocalLibraryTitleEndpoints,
} from './library-title';

function secureAssistant(destination: string, apiKey: string) {
  return {
    id: `a-${destination}`,
    type: 'SECURE',
    endpoints: [{ type: 'LOCAL_SERVER', destination, apiKey }],
  };
}

describe('library-title', () => {
  test('目印のタイトルだけをローカルにあると判定すること', () => {
    expect(isLibraryTitleStoredLocally(LOCAL_LIBRARY_TITLE_MARKER)).toBe(true);
    expect(isLibraryTitleStoredLocally('普通の名前')).toBe(false);
    expect(isLibraryTitleStoredLocally(null)).toBe(false);
  });

  test('空白だけ・256 文字以上の名前は保存できないこと', () => {
    expect(isSavableLibraryTitle('名前')).toBe(true);
    expect(isSavableLibraryTitle('   ')).toBe(false);
    expect(isSavableLibraryTitle('a'.repeat(255))).toBe(true);
    expect(isSavableLibraryTitle('a'.repeat(256))).toBe(false);
  });

  test('目印の行を接続先ごとにまとめ、接続先の無い行は問い合わせられない側に入れること', () => {
    const assistant = secureAssistant('http://local.test', 'k1');
    const plan = planLocalLibraryTitleRequests([
      { id: 'l1', title: LOCAL_LIBRARY_TITLE_MARKER, assistant },
      { id: 'l2', title: LOCAL_LIBRARY_TITLE_MARKER, assistant: { ...assistant, id: 'other' } },
      { id: 'l3', title: LOCAL_LIBRARY_TITLE_MARKER, assistant: null },
      { id: 'l4', title: '普通', assistant },
    ]);

    expect(plan.requests).toEqual([
      { destination: 'http://local.test', apiKey: 'k1', libraryIds: ['l1', 'l2'] },
    ]);
    expect(plan.unresolvableIds).toEqual(['l3']);
  });

  test('取得できた行はそのタイトル、できない行は取得できない状態、目印でない行はそのままにすること', () => {
    const result = applyLocalLibraryTitles(
      [
        { id: 'l1', title: LOCAL_LIBRARY_TITLE_MARKER },
        { id: 'l2', title: LOCAL_LIBRARY_TITLE_MARKER },
        { id: 'l3', title: '普通' },
      ],
      new Map([['l1', 'ローカル']]),
    );

    expect(result).toEqual([
      { id: 'l1', title: 'ローカル', titleStoredLocally: true, titleUnavailable: false },
      { id: 'l2', title: '', titleStoredLocally: true, titleUnavailable: true },
      { id: 'l3', title: '普通', titleStoredLocally: false, titleUnavailable: false },
    ]);
  });

  test('検索の問い合わせ先は同じ接続先を 1 つにまとめ、SECURE でないアシスタントを除くこと', () => {
    const endpoints = uniqueLocalLibraryTitleEndpoints([
      secureAssistant('http://local.test', 'k1'),
      { ...secureAssistant('http://local.test', 'k1'), id: 'dup' },
      { id: 'n', type: 'NORMAL', endpoints: [] },
    ]);

    expect(endpoints).toEqual([{ destination: 'http://local.test', apiKey: 'k1' }]);
  });
});
