import { apiClient } from '@/lib/api-client';
import { API_PATHS } from '@/lib/constants/api-paths';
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
 * 送れない理由・照会の失敗のどちらでもクラウドを出さない（ローカルは選べるので false で返す）。
 */
export async function isCloudAllowed(check: () => Promise<unknown>): Promise<boolean> {
  try {
    await check();
    return true;
  } catch {
    // 送れない理由（CloudSourceError・RoomLearningError）も照会の通信失敗（共通のエラートーストが出る）も、
    // クラウドを候補から外すだけにする。理由の案内は確定時に出す
    return false;
  }
}

/** 送れない理由に対応する案内の翻訳キー */
export function cloudSourceErrorKey(error: CloudSourceError): string {
  return error.reason === 'unconfirmed'
    ? 'FEEDBACK.ADD_LEARNING_CLOUD_SOURCE_UNCONFIRMED'
    : 'FEEDBACK.ADD_LEARNING_CONTENT_MISSING';
}
