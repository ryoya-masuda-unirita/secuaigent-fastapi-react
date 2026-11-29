import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { addIfLocalFolder } from '@/components/features/admin/feedback/feedback-local-learning';
import { LEARNING_FOLDERS_QUERY_KEY } from '@/hooks/use-training-data';
import { apiClient } from '@/lib/api-client';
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
import type { AdditionalLearningTarget } from '@/types/training-data.types';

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

export interface AddAdditionalLearningVariables {
  indexId: string;
  /** 回答精度タブは `feedbackId`、満足度タブは `roomId` を送る（混ぜない） */
  target: AdditionalLearningTarget;
  /**
   * 学習する本文を作る。送信先が決まってから呼ぶ（クラウドへは通常の回答と確かめた原文だけを送るため）。
   * 送れなければ例外を投げ、登録リクエストを送らない
   */
  buildContent: (destination: LearningDestination) => Promise<File>;
}

/**
 * 追加学習の登録（移植元 `addAdditionalLearning`）。成功したら両タブの一覧を読み直す。
 * 失敗の通知は api-client の共通エラートースト（ローカル用サーバーの HTTP 以外の失敗は `viaLocalServer`）が出す
 */
export function useAddAdditionalLearning() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ indexId, target, buildContent }: AddAdditionalLearningVariables) => {
      // ローカルの学習先フォルダはローカル用サーバーへ送る（クラウドは断るため）
      if (await addIfLocalFolder(indexId, target, () => buildContent('LOCAL'))) return;
      // 初回・再送のどちらもここを通るため、クラウドへ渡す直前の出所の確認は buildContent('CLOUD') に置く
      const content = await buildContent('CLOUD');
      const body = new FormData();
      if ('feedbackId' in target) body.append('feedbackId', target.feedbackId);
      else body.append('roomId', target.roomId);
      body.append('content', content);
      return apiClient.post<void>(API_PATHS.INDEXES.ADDITIONAL_LEARNING(indexId), body);
    },
    onSuccess: (_data, { target }) =>
      queryClient.invalidateQueries({
        queryKey: [FEEDBACK_QUERY_KEY, 'feedbackId' in target ? 'accuracy' : 'satisfaction'],
      }),
  });
}
