import { apiClient } from '@/lib/api-client';
import { buildLocalMessageContentsUrl } from '@/lib/chat/message-content-endpoint';
import { API_PATHS } from '@/lib/constants/api-paths';
import type { ExternalServerInfo } from '@/types/admin/feedback.types';
import type {
  MessageContentApiItem,
  MessageContentsApiResponse,
  MessagesListApiResponse,
} from '@/types/chat/message-api.type';
import { RoomLearningError } from './room-learning-contents';
import { selectVisibleThread } from './room-thread';

// 移植元 feedback-list/services/feedback-learning-source.ts（NAW-1462）
//
// セキュアの回答の本文は回答元のローカル用サーバーにだけあり、管理サーバー（クラウド）には無い。
// クラウドの学習先へ送ってよいのは、学習する回答がすべて管理サーバーの原文と一対一で対応し、
// 正常に生成された通常の回答だと確かめられたときだけにする。

/**
 * クラウドの学習先へ送れない理由。
 * - `unconfirmed`: 管理サーバーの原文と学習対象のメッセージ ID が一対一で対応しない（セキュア・出所不明）
 * - `missing`: ID は一致したが、生成に失敗している・回答が空
 */
export type CloudSourceErrorReason = 'unconfirmed' | 'missing';

export class CloudSourceError extends Error {
  readonly reason: CloudSourceErrorReason;

  constructor(reason: CloudSourceErrorReason, message: string) {
    super(message);
    this.name = 'CloudSourceError';
    this.reason = reason;
  }
}

/** 回答精度の評価行のうち、出所の確認に使う項目 */
export interface AccuracyLearningSource {
  messageId?: string;
  /** 一覧 API に管理サーバー側の本文があったか */
  hasServerContent: boolean;
  /** 回答元のローカル用サーバーの接続情報（一覧 API の `assistantIdToServerMap`。本文が無い行だけに返る） */
  localServer?: ExternalServerInfo;
}

/**
 * 学習する本文の取得通信が失敗した。登録リクエストは送っていない。
 * 本文取得の `ApiError` のままだと、学習先の操作が「登録を送ったが結果が分からない」と区別できないため包む
 * （移植元 NAW-1462 6156137b5）。通信エラーの案内は api-client の共通エラートーストが出している
 */
export class LearningContentFetchError extends Error {
  /** 元の通信エラー */
  readonly cause: unknown;

  constructor(message: string, cause: unknown) {
    super(message);
    this.name = 'LearningContentFetchError';
    this.cause = cause;
  }
}

/**
 * 管理サーバーの原文が、学習対象の ID と一対一で対応する正常な回答かを確かめる。
 * 対応しなければ `CloudSourceError` を投げる。
 */
export function requireCloudContents(
  messageIds: string[],
  contents: MessageContentApiItem[],
): MessageContentApiItem[] {
  const byId = new Map<string, MessageContentApiItem[]>();
  for (const content of contents) {
    byId.set(content.messageId, [...(byId.get(content.messageId) ?? []), content]);
  }
  const uniqueIds = new Set(messageIds);
  const matched =
    messageIds.length > 0 &&
    uniqueIds.size === messageIds.length &&
    contents.length === messageIds.length &&
    messageIds.every((id) => byId.get(id)?.length === 1);
  if (!matched) {
    throw new CloudSourceError(
      'unconfirmed',
      '通常の回答であることを確認できないため、クラウドの学習先へ送りません',
    );
  }
  const ordered = messageIds.map((id) => byId.get(id)![0]);
  if (ordered.some((content) => content.status !== 'OK' || !content.answer)) {
    throw new CloudSourceError(
      'missing',
      '回答の内容を取り出せないため、クラウドの学習先へ送りません',
    );
  }
  return ordered;
}

async function fetchServerContents(messageIds: string[]): Promise<MessageContentApiItem[]> {
  return apiClient.post<MessageContentsApiResponse>(API_PATHS.MESSAGES.CONTENTS, { messageIds });
}

/**
 * 回答精度の評価行について、クラウドへ送る原文を管理サーバーから取る。
 * 一覧に管理サーバー側の本文が無い行（セキュアなど）は照会せずに断る。
 */
export async function fetchAccuracyCloudContent(
  source: AccuracyLearningSource,
): Promise<MessageContentApiItem> {
  if (!source.messageId || !source.hasServerContent) {
    throw new CloudSourceError(
      'unconfirmed',
      '通常の回答であることを確認できないため、クラウドの学習先へ送りません',
    );
  }
  const contents = await fetchServerContents([source.messageId]);
  return requireCloudContents([source.messageId], contents)[0];
}

/**
 * 回答精度の評価行について、ローカルの学習先へ送る原文を取る（移植元 `addAdditionalLearning` の本文取得、NAW-1462 BF-04）。
 * 一覧に管理サーバー側の本文がある行は管理サーバーから、無い行（セキュア）は回答元のローカル用サーバーから、
 * 評価した 1 件だけを取る。回答元が分からない・ID が一致しない・生成に失敗している・回答が空なら
 * `CloudSourceError('missing')` を投げる（一覧の概要 `-` のまま学習させない）
 */
export async function fetchAccuracyLocalContent(
  source: AccuracyLearningSource,
): Promise<MessageContentApiItem> {
  const messageId = source.messageId;
  let contents: MessageContentApiItem[] = [];
  if (messageId && source.hasServerContent) {
    contents = await fetchServerContents([messageId]);
  } else if (messageId && source.localServer?.url && source.localServer.authKey) {
    // 絶対 URL はベース URL を付けず、401 でもセッションを破棄しない（api-client の仕様）
    contents = await apiClient.post<MessageContentsApiResponse>(
      buildLocalMessageContentsUrl(source.localServer.url),
      { messageIds: [messageId] },
      { headers: { 'X-Server-Auth-Key': source.localServer.authKey } },
    );
  }
  const content = contents.length === 1 ? contents[0] : undefined;
  if (
    !messageId ||
    content?.messageId !== messageId ||
    content.status !== 'OK' ||
    !content.answer?.trim()
  ) {
    throw new CloudSourceError(
      'missing',
      '評価した回答の原文を確認できないため、追加学習を送りません',
    );
  }
  return content;
}

/**
 * 満足度のルームについて、学習する会話（表示中の分岐）の原文を管理サーバーから取る。
 * 学習しない過去の分岐は数えない。
 */
export async function fetchRoomCloudContents(roomId: string): Promise<MessageContentApiItem[]> {
  const list = await apiClient.get<MessagesListApiResponse>(API_PATHS.MESSAGES.LIST, {
    params: { roomId },
  });
  const thread = selectVisibleThread(list.messages ?? []);
  if (thread.length === 0) {
    throw new RoomLearningError('empty', 'ルームにやり取りが無いため、追加学習を送りません');
  }
  const messageIds = thread.map((message) => message.id);
  const contents = await fetchServerContents(messageIds);
  return requireCloudContents(messageIds, contents);
}

/**
 * クラウドの学習先を候補に出してよいかを調べる。
 * 送れない理由（`CloudSourceError`・`RoomLearningError`）なら false を返す。理由の案内は確定時に出す。
 * 照会の通信失敗はそのまま投げ、候補の状態を「確認できない」にする（正常に調べてクラウド不可だった場合と区別する。
 * 移植元 `observeFolderCandidates`）
 */
export async function isCloudAllowed(check: () => Promise<unknown>): Promise<boolean> {
  try {
    await check();
    return true;
  } catch (error) {
    if (error instanceof CloudSourceError || error instanceof RoomLearningError) return false;
    throw error;
  }
}

/** 送れない理由に対応する案内の翻訳キー */
export function cloudSourceErrorKey(error: CloudSourceError): string {
  return error.reason === 'unconfirmed'
    ? 'FEEDBACK.ADD_LEARNING_CLOUD_SOURCE_UNCONFIRMED'
    : 'FEEDBACK.ADD_LEARNING_CONTENT_MISSING';
}
