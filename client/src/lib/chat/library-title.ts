import {
  findSecureLocalEndpoint,
  resolveAssistantEndpoint,
} from '@/lib/chat/message-content-endpoint';
import type { MessageListAssistant } from '@/types/chat/message-api.type';

// 移植元 chat/utils/library-title.util.ts（NAW-1471）

/**
 * タイトルがローカル（secuaigent-server-local）にあることを示す、NAW の `libraries.title` の目印。
 * 定義元は server の目印の定数。値を変えるときは server・secuaigent-server-local と同時に変える。
 */
export const LOCAL_LIBRARY_TITLE_MARKER = '__SECURE_LOCAL_TITLE__';

/** NAW の LibraryUpdateRequest.name（空白不可・255 文字まで）と同じ基準 */
const LIBRARY_TITLE_MAX_LENGTH = 255;

export interface LibraryTitleSource {
  id: string;
  title: string | null;
  assistant?: MessageListAssistant | null;
}

export interface LocalLibraryTitleEndpoint {
  destination: string;
  apiKey: string;
}

export interface LocalLibraryTitleRequest extends LocalLibraryTitleEndpoint {
  libraryIds: string[];
}

export interface LocalLibraryTitlePlan {
  requests: LocalLibraryTitleRequest[];
  /** 目印のライブラリのうち、接続先が分からず問い合わせられないもの */
  unresolvableIds: string[];
}

export interface ResolvedLibraryTitle {
  title: string;
  titleStoredLocally: boolean;
  /** タイトルがローカルにあるが、取得できなかった */
  titleUnavailable: boolean;
}

/**
 * タイトルが目印（ローカルにある）かを返す。
 *
 * Parameters
 * ----------
 * title : string | null | undefined
 *     NAW が返したタイトル。
 *
 * Returns
 * -------
 * boolean
 *     目印なら true。
 */
export function isLibraryTitleStoredLocally(title: string | null | undefined): boolean {
  return title === LOCAL_LIBRARY_TITLE_MARKER;
}

/**
 * ローカルに保存してよい名前かを返す。
 * タイトルがローカルにあるライブラリは NAW に目印を送るため、名前の検証が NAW で効かない。
 * NAW で共有・タグだけが保存されてからローカルで弾かれないよう、送る前に NAW と同じ基準で確かめる。
 *
 * Parameters
 * ----------
 * title : string
 *     保存しようとしている名前。
 *
 * Returns
 * -------
 * boolean
 *     空白だけでなく、255 文字以下なら true。
 */
export function isSavableLibraryTitle(title: string): boolean {
  return title.trim().length > 0 && title.length <= LIBRARY_TITLE_MAX_LENGTH;
}

/**
 * アシスタントの、タイトルを問い合わせられるローカルの接続先を返す。
 *
 * Parameters
 * ----------
 * assistant : MessageListAssistant | null | undefined
 *     ライブラリを作ったアシスタント。
 *
 * Returns
 * -------
 * LocalLibraryTitleEndpoint | null
 *     SECURE でない・接続先の情報が足りないときは null。
 */
export function toLocalLibraryTitleEndpoint(
  assistant: MessageListAssistant | null | undefined,
): LocalLibraryTitleEndpoint | null {
  if (!assistant) return null;
  const resolved = resolveAssistantEndpoint(assistant);
  const destination = findSecureLocalEndpoint(assistant)?.destination;
  if (resolved.kind !== 'local' || !destination) return null;
  return { destination, apiKey: resolved.apiKey };
}

function endpointKey(endpoint: LocalLibraryTitleEndpoint): string {
  return `${endpoint.destination}\n${endpoint.apiKey}`;
}

/**
 * タイトルがローカルにあるライブラリを、接続先ごとに 1 回で問い合わせられるようにまとめる。
 *
 * Parameters
 * ----------
 * items : LibraryTitleSource[]
 *     一覧の行。目印でない行は無視する。
 *
 * Returns
 * -------
 * LocalLibraryTitlePlan
 *     接続先ごとの問い合わせと、問い合わせられない行の ID。
 */
export function planLocalLibraryTitleRequests(items: LibraryTitleSource[]): LocalLibraryTitlePlan {
  const requestsByKey = new Map<string, LocalLibraryTitleRequest>();
  const unresolvableIds: string[] = [];
  for (const item of items.filter((i) => isLibraryTitleStoredLocally(i.title))) {
    const endpoint = toLocalLibraryTitleEndpoint(item.assistant);
    if (!endpoint) {
      unresolvableIds.push(item.id);
      continue;
    }
    const key = endpointKey(endpoint);
    const request = requestsByKey.get(key) ?? { ...endpoint, libraryIds: [] };
    request.libraryIds.push(item.id);
    requestsByKey.set(key, request);
  }
  return { requests: [...requestsByKey.values()], unresolvableIds };
}

/**
 * 目印の行をローカルのタイトルに置き換える。localTitles に無い行は「取得できない」状態にし、目印を表示に出さない。
 *
 * Parameters
 * ----------
 * items : T[]
 *     一覧の行。
 * localTitles : ReadonlyMap<string, string>
 *     ローカルから取得したタイトル（ライブラリ ID → タイトル）。
 *
 * Returns
 * -------
 * (T & ResolvedLibraryTitle)[]
 *     タイトルを置き換え、ローカルにあるか・取得できたかを足した行。
 */
export function applyLocalLibraryTitles<T extends LibraryTitleSource>(
  items: T[],
  localTitles: ReadonlyMap<string, string>,
): (T & ResolvedLibraryTitle)[] {
  return items.map((item) => {
    if (!isLibraryTitleStoredLocally(item.title)) {
      return { ...item, title: item.title ?? '', titleStoredLocally: false, titleUnavailable: false };
    }
    const localTitle = localTitles.get(item.id);
    return {
      ...item,
      title: localTitle ?? '',
      titleStoredLocally: true,
      titleUnavailable: localTitle === undefined,
    };
  });
}

/**
 * 検索の問い合わせ先を返す。同じ接続先を使うアシスタントが複数あっても 1 回だけ問い合わせる。
 *
 * Parameters
 * ----------
 * assistants : MessageListAssistant[]
 *     目印のライブラリを持つアシスタント。
 *
 * Returns
 * -------
 * LocalLibraryTitleEndpoint[]
 *     重複を除いた接続先。
 */
export function uniqueLocalLibraryTitleEndpoints(
  assistants: MessageListAssistant[],
): LocalLibraryTitleEndpoint[] {
  const endpointsByKey = new Map<string, LocalLibraryTitleEndpoint>();
  for (const assistant of assistants) {
    const endpoint = toLocalLibraryTitleEndpoint(assistant);
    if (endpoint) endpointsByKey.set(endpointKey(endpoint), endpoint);
  }
  return [...endpointsByKey.values()];
}
