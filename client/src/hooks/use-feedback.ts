import { useQuery } from '@tanstack/react-query';
import { LearningContentFetchError } from '@/components/features/admin/feedback/feedback-learning-source';
import { addIfLocalFolder } from '@/components/features/admin/feedback/feedback-local-learning';
import { LEARNING_FOLDERS_QUERY_KEY } from '@/hooks/use-training-data';
import { ApiError, apiClient } from '@/lib/api-client';
import { API_PATHS } from '@/lib/constants/api-paths';
import { fetchAllPages, totalElementsOf } from '@/lib/utils/fetch-all-pages';
import type { AssistantApiItem } from '@/types/admin/assistant.types';
import type {
  GetFeedbackUserViewModel,
  GetMessageFeedbackViewModel,
  GetRoomFeedbackViewModel,
} from '@/types/admin/feedback.types';
import type { PagedResponse } from '@/types/api-response.type';
import type { RoomFeedbackRating } from '@/types/chat/chat-room.type';
import type {
  AdditionalLearningTarget,
  FeedbackLearningFile,
} from '@/types/training-data.types';
import type { AddLearning } from '@/components/features/admin/feedback/feedback-learning-operation';

// 移植元 feedback-list の FeedbackMessageApiService・FeedbackRoomService・FeedbackUserApiService・
// FeedbackListOptionsService をまとめたもの。

/** 追加学習のあとに一覧を読み直すための key の先頭（移植元の `['feedback', 'accuracy' | 'satisfaction']`） */
const FEEDBACK_QUERY_KEY = 'feedback';

/** 移植元 app.config.ts の QueryClient の `staleTime`（5 分）。選択肢は頻繁に変わらないので揃える */
const OPTIONS_STALE_TIME_MS = 5 * 60 * 1000;

export interface FeedbackMessageQueryParams {
  assistantId?: string;
  rating?: string;
  folderId?: string;
  page?: number;
  size?: number;
  sortField?: string;
  sortOrder?: string;
}

export interface FeedbackRoomQueryParams {
  assistantId?: string;
  rating?: RoomFeedbackRating | 'UNRATED';
  folderId?: string;
  page?: number;
  size?: number;
  sortField?: string;
  sortOrder?: string;
}

export interface FeedbackUserQueryParams {
  page?: number;
  size?: number;
  responseStatus?: string;
  satisfaction?: string;
  sortField?: string;
  sortOrder?: string;
}

/** 追加学習先のフォルダ（移植元 `LearningFolderItem`） */
export interface LearningFolder {
  id: string;
  name: string;
  description: string;
  category: string;
  /** フォルダの種別（`LOCAL` ならローカル。それ以外はクラウド） */
  type: string;
}

/** 学習する本文を作る送信先 */
export type LearningDestination = 'LOCAL' | 'CLOUD';

/** 回答精度タブの一覧（移植元 `accuracyQuery`）。タブを開くたびに読み直す */
export function useFeedbackMessages(params: FeedbackMessageQueryParams) {
  return useQuery({
    queryKey: [FEEDBACK_QUERY_KEY, 'accuracy', params],
    refetchOnMount: 'always',
    queryFn: () =>
      apiClient.get<GetMessageFeedbackViewModel>(API_PATHS.ADMIN.FEEDBACK_MESSAGES.LIST, {
        params: { ...params },
      }),
  });
}

/** チャット満足度タブの一覧（移植元 `createRoomFeedbackQuery`） */
export function useFeedbackRooms(params: FeedbackRoomQueryParams) {
  return useQuery({
    queryKey: [FEEDBACK_QUERY_KEY, 'satisfaction', params],
    queryFn: () =>
      apiClient.get<GetRoomFeedbackViewModel>(API_PATHS.ADMIN.FEEDBACK_ROOMS.LIST, {
        params: { ...params },
      }),
  });
}

/** 回答数一覧タブの一覧（移植元 `injectFeedbackUsersQuery`） */
export function useFeedbackUsers(params: FeedbackUserQueryParams) {
  return useQuery({
    queryKey: [FEEDBACK_QUERY_KEY, 'users', params],
    queryFn: () =>
      apiClient.get<GetFeedbackUserViewModel>(API_PATHS.ADMIN.FEEDBACK_USERS.LIST, {
        params: { ...params },
      }),
  });
}

/**
 * 絞り込みのアシスタント選択肢。ユーザー向け `/assistants` ではなく管理者向け一覧を使う（移植元 `adminAssistantsQuery`）。
 * 全ページを順に取る（既定の 20 件だけでは、21 件目以降のアシスタントで絞り込めない）
 */
export function useFeedbackAssistants() {
  return useQuery({
    queryKey: [FEEDBACK_QUERY_KEY, 'assistant-options'],
    staleTime: OPTIONS_STALE_TIME_MS,
    queryFn: () =>
      fetchAllPages(async (page, size) => {
        const res = await apiClient.get<PagedResponse<AssistantApiItem>>(
          API_PATHS.ADMIN.ASSISTANTS.LIST,
          { params: { page, size } },
        );
        return { items: res.content, total: res.totalElements };
      }),
  });
}

/**
 * 追加学習先フォルダの一覧。`/admin/learning-folders` は backend にないため `/admin/indexes` を使う
 * （移植元 `learningFoldersQuery`。説明・カテゴリは持たないので空にする）
 */
export function useLearningFolders() {
  return useQuery({
    queryKey: LEARNING_FOLDERS_QUERY_KEY,
    staleTime: OPTIONS_STALE_TIME_MS,
    queryFn: async (): Promise<LearningFolder[]> => {
      // 全ページを順に取る（既定の 20 件だけでは、21 件目以降のフォルダを追加学習先に選べない）
      const items = await fetchAllPages(async (page, size) => {
        const res = await apiClient.get<IndexListItem[] | { content: IndexListItem[] }>(
          API_PATHS.INDEXES.LIST,
          { params: { page, size } },
        );
        const content = Array.isArray(res) ? res : (res?.content ?? []);
        return { items: content, total: totalElementsOf(res, content.length) };
      });
      return items.map((item) => ({
        id: item.id,
        name: item.name,
        description: '',
        category: '',
        type: item.type,
      }));
    },
  });
}

interface IndexListItem {
  id: string;
  name: string;
  type: string;
}

export interface AddAdditionalLearningOptions {
  /** 回答精度タブは `feedbackId`、満足度タブは `roomId` を送る（混ぜない） */
  target: AdditionalLearningTarget;
  /**
   * 学習する本文を作る。送信先が決まってから呼ぶ（クラウドへは通常の回答と確かめた原文だけを送るため）。
   * 送れなければ例外を投げ、登録リクエストを送らない
   */
  buildContent: (destination: LearningDestination) => Promise<File>;
}

/**
 * 操作 ID 付きの追加学習を送る関数を作る（移植元 `addAdditionalLearning`）。学習先の操作（`execute`）から呼ばれる。
 * ローカルの学習先はローカル用サーバーへ、クラウドは操作 ID 付きの追加学習 API へ送る。
 * 失敗の通知は api-client の共通エラートースト（ローカル用サーバーの HTTP 以外の失敗は `addIfLocalFolder`）が出す
 */
export function createAddLearning({ target, buildContent }: AddAdditionalLearningOptions): AddLearning {
  // 本文取得の通信失敗を、登録を送ったあとの失敗と取り違えないよう包む（移植元 NAW-1462 6156137b5）。
  // そのままだと初回の追加でも「結果不明」が残り、未送信の行を選び直せなくなる
  const build = async (destination: LearningDestination) => {
    try {
      return await buildContent(destination);
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      throw new LearningContentFetchError(
        '学習する本文を取得できないため、追加学習を送りません',
        error,
      );
    }
  };
  return async (indexId, operationId, connection, dispatch) => {
    const local = await addIfLocalFolder(
      indexId,
      target,
      () => build('LOCAL'),
      operationId,
      connection,
      dispatch,
    );
    if (local) return local;
    // 初回・再送のどちらもここを通るため、クラウドへ渡す直前の出所の確認は buildContent('CLOUD') に置く
    const content = await build('CLOUD');
    const body = new FormData();
    if ('feedbackId' in target) body.append('feedbackId', target.feedbackId);
    else body.append('roomId', target.roomId);
    body.append('content', content);
    const send = () =>
      apiClient.post<FeedbackLearningFile>(
        API_PATHS.INDEXES.ADDITIONAL_LEARNING_OPERATION(indexId, operationId),
        body,
      );
    return dispatch ? dispatch(send) : send();
  };
}

/** 追加学習のあとに読み直す一覧の key（回答精度は `accuracy`、満足度は `satisfaction`） */
export function feedbackListQueryKey(target: AdditionalLearningTarget) {
  return [FEEDBACK_QUERY_KEY, 'feedbackId' in target ? 'accuracy' : 'satisfaction'] as const;
}
