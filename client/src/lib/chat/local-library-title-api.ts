import { apiClient } from '@/lib/api-client';
import {
  applyLocalLibraryTitles,
  planLocalLibraryTitleRequests,
  toLocalLibraryTitleEndpoint,
  uniqueLocalLibraryTitleEndpoints,
  type LibraryTitleSource,
  type LocalLibraryTitleEndpoint,
  type ResolvedLibraryTitle,
} from '@/lib/chat/library-title';
import {
  buildLocalLibraryTitleSearchUrl,
  buildLocalLibraryTitlesUrl,
  buildLocalLibraryTitleUrl,
} from '@/lib/chat/message-content-endpoint';
import type { MessageListAssistant } from '@/types/chat/message-api.type';

// 移植元 chat/services/local-library-title-api.service.ts（NAW-1471）。
// NAW の `libraries.title` には目印しか無いため、表示・検索・編集はここを通して secuaigent-server-local に問い合わせる。

const LOCAL_AUTH_HEADER = 'X-Server-Auth-Key';

interface LocalLibraryTitlesResponse {
  data: { libraryId: string; title: string }[];
}

interface LocalLibraryTitleSearchResponse {
  data: string[];
}

function authHeaders(endpoint: LocalLibraryTitleEndpoint): Record<string, string> {
  return { [LOCAL_AUTH_HEADER]: endpoint.apiKey };
}

/**
 * 目印の行をローカルのタイトルに置き換える。ローカルサーバーに届かない接続先の行は「取得できない」状態にする。
 *
 * Parameters
 * ----------
 * items : T[]
 *     一覧の行。
 *
 * Returns
 * -------
 * Promise<(T & ResolvedLibraryTitle)[]>
 *     タイトルを置き換えた行。問い合わせの失敗では投げない（その行だけ取得できない状態にする）。
 */
export async function resolveLibraryTitles<T extends LibraryTitleSource>(
  items: T[],
): Promise<(T & ResolvedLibraryTitle)[]> {
  const plan = planLocalLibraryTitleRequests(items);
  const results = await Promise.allSettled(
    plan.requests.map((request) =>
      apiClient.post<LocalLibraryTitlesResponse>(
        buildLocalLibraryTitlesUrl(request.destination),
        { libraryIds: request.libraryIds },
        { headers: authHeaders(request), skipGlobalErrorToast: true },
      ),
    ),
  );
  const localTitles = new Map<string, string>();
  for (const result of results) {
    if (result.status !== 'fulfilled') continue;
    for (const { libraryId, title } of result.value.data) {
      localTitles.set(libraryId, title);
    }
  }
  return applyLocalLibraryTitles(items, localTitles);
}

/**
 * 接続先ごとにローカルでタイトルを検索し、一致したライブラリ ID を返す。
 * 一部の接続先だけの結果を検索結果として見せないよう、どれかが失敗したら失敗にする（共通のエラー表示で知らせる）。
 *
 * Parameters
 * ----------
 * keyword : string
 *     検索語（前後の空白を除いたもの）。
 * assistants : MessageListAssistant[]
 *     問い合わせ先のアシスタント（`GET /api/libraries/local-title-sources`）。
 *
 * Returns
 * -------
 * Promise<string[]>
 *     一致したライブラリ ID。
 *
 * Raises
 * ------
 * ApiError
 *     どれかの接続先の検索に失敗したとき。
 */
export async function searchLocalLibraryIds(
  keyword: string,
  assistants: MessageListAssistant[],
): Promise<string[]> {
  const responses = await Promise.all(
    uniqueLocalLibraryTitleEndpoints(assistants).map((endpoint) =>
      apiClient.post<LocalLibraryTitleSearchResponse>(
        buildLocalLibraryTitleSearchUrl(endpoint.destination),
        { keyword },
        { headers: authHeaders(endpoint) },
      ),
    ),
  );
  return responses.flatMap((response) => response.data);
}

/**
 * ローカルにライブラリのタイトルを保存する。
 *
 * Parameters
 * ----------
 * assistant : MessageListAssistant | null | undefined
 *     ライブラリを作ったアシスタント。
 * libraryId : string
 *     ライブラリ ID。
 * title : string
 *     保存するタイトル。
 * options : { skipGlobalErrorToast: boolean }
 *     呼び出し元が自分で失敗を表示するなら true（共通のエラー表示を重ねない）。
 *
 * Raises
 * ------
 * Error
 *     ローカルの接続先が分からないとき。保存の失敗は `ApiError`。
 */
export async function updateLocalLibraryTitle(
  assistant: MessageListAssistant | null | undefined,
  libraryId: string,
  title: string,
  options: { skipGlobalErrorToast: boolean },
): Promise<void> {
  const endpoint = toLocalLibraryTitleEndpoint(assistant);
  if (!endpoint) {
    throw new Error('Local library title endpoint is not available');
  }
  await apiClient.put<void>(
    buildLocalLibraryTitleUrl(endpoint.destination, libraryId),
    { title },
    { headers: authHeaders(endpoint), skipGlobalErrorToast: options.skipGlobalErrorToast },
  );
}
