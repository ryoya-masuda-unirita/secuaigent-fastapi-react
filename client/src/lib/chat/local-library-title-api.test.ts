import { http, HttpResponse } from 'msw';
import { describe, expect, test } from 'vitest';
import { server } from '@/test/setup';
import { LOCAL_LIBRARY_TITLE_MARKER } from './library-title';
import {
  resolveLibraryTitles,
  searchLocalLibraryIds,
  updateLocalLibraryTitle,
} from './local-library-title-api';

function secureAssistant(destination: string) {
  return {
    id: `a-${destination}`,
    type: 'SECURE',
    endpoints: [{ type: 'LOCAL_SERVER', destination, apiKey: 'key' }],
  };
}

describe('local-library-title-api', () => {
  test('届かない接続先の行だけを取得できない状態にすること', async () => {
    server.use(
      http.post('http://ok.test/api/libraries/titles', () =>
        HttpResponse.json({ data: [{ libraryId: 'l1', title: '取れた' }] }),
      ),
      http.post('http://ng.test/api/libraries/titles', () => HttpResponse.error()),
    );

    const result = await resolveLibraryTitles([
      { id: 'l1', title: LOCAL_LIBRARY_TITLE_MARKER, assistant: secureAssistant('http://ok.test') },
      { id: 'l2', title: LOCAL_LIBRARY_TITLE_MARKER, assistant: secureAssistant('http://ng.test') },
    ]);

    expect(result.map((r) => [r.title, r.titleUnavailable])).toEqual([
      ['取れた', false],
      ['', true],
    ]);
  });

  test('どれかの接続先の検索に失敗したら失敗にすること', async () => {
    server.use(
      http.post('http://ok.test/api/libraries/titles/search', () => HttpResponse.json({ data: ['l1'] })),
      http.post('http://ng.test/api/libraries/titles/search', () =>
        HttpResponse.json({ message: 'ng' }, { status: 500 }),
      ),
    );

    await expect(
      searchLocalLibraryIds('a', [secureAssistant('http://ok.test'), secureAssistant('http://ng.test')]),
    ).rejects.toThrow();
  });

  test('接続先ごとの検索結果の ID をまとめて返すこと', async () => {
    server.use(
      http.post('http://a.test/api/libraries/titles/search', () => HttpResponse.json({ data: ['l1'] })),
      http.post('http://b.test/api/libraries/titles/search', () => HttpResponse.json({ data: ['l2'] })),
    );

    await expect(
      searchLocalLibraryIds('a', [secureAssistant('http://a.test'), secureAssistant('http://b.test')]),
    ).resolves.toEqual(['l1', 'l2']);
  });

  test('接続先が分からないときはタイトルを保存せずに失敗すること', async () => {
    await expect(
      updateLocalLibraryTitle(null, 'l1', '名前', { skipGlobalErrorToast: true }),
    ).rejects.toThrow('Local library title endpoint is not available');
  });
});
