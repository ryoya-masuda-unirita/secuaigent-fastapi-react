import i18n from 'i18next';
import {
  addFeedbackLearning,
  LocalLearningResultUnknownError,
} from '@/components/features/admin/training-data/local-training-api';
import { useToastStore } from '@/components/shared/toast-store';
import { fetchTrainingFolder } from '@/hooks/use-training-data-detail';
import { ApiError, apiClient, resolveTenantId } from '@/lib/api-client';
import { API_PATHS } from '@/lib/constants/api-paths';
import { useAuthStore } from '@/store/auth-store';
import type {
  AdditionalLearningTarget,
  FeedbackLearningFile,
  LearningRequestDispatch,
  LocalLearningConnection,
} from '@/types/training-data.types';
import { CloudSourceError, LearningContentFetchError } from './feedback-learning-source';
import { RoomLearningError } from './room-learning-contents';

// 移植元 feedback-list/services/feedback-local-learning.service.ts
//
// クラウドの API サーバーはローカルの学習先フォルダの追加学習を断るため、フォルダの接続先（ローカル用サーバー）へ送る。
// ローカルで学習したファイルは、クラウドの一覧に記録して学習先として表示する（NAW-1415）。
// 回答精度・満足度の両方から使うため、振り分けをここに 1 つだけ置く。

/** ローカルで追加学習は済んだが、クラウドの一覧へ記録できなかった（記録だけを再試行する） */
export class LocalLearningReflectionError extends Error {
  /** 元の失敗（tsconfig の lib に Error の cause が無いため自前で持つ） */
  readonly cause: unknown;
  readonly receipt: FeedbackLearningFile;

  constructor(receipt: FeedbackLearningFile, options?: { cause?: unknown }) {
    super('ローカルの追加学習結果をクラウドの一覧へ反映できませんでした');
    this.cause = options?.cause;
    this.name = 'LocalLearningReflectionError';
    this.receipt = receipt;
  }
}

interface FeedbackLearningScope {
  tenantId: string;
  userId: string;
}

function currentScope(): FeedbackLearningScope {
  const userId = useAuthStore.getState().user?.id;
  if (!userId) throw new Error('ログイン中のユーザーが取れません');
  return { tenantId: resolveTenantId(), userId };
}

function isCurrentScope(scope: FeedbackLearningScope): boolean {
  return (
    scope.tenantId === resolveTenantId() && scope.userId === useAuthStore.getState().user?.id
  );
}

function assertScope(scope: FeedbackLearningScope): void {
  if (!isCurrentScope(scope)) throw new Error('追加学習の処理中にログイン情報が変わりました');
}

/** 移植元 `reflectLearnedFile`。ローカルで学習したファイルを、クラウドの一覧へ記録する */
export async function reflectLearnedFile(
  target: AdditionalLearningTarget,
  file: FeedbackLearningFile,
): Promise<void> {
  try {
    const scope = currentScope();
    await apiClient.put<void>(
      API_PATHS.ADMIN.FEEDBACK_LEARNING_FILES.LOCAL(file.indexId, file.id),
      { ...target, createdAt: file.createdAt },
      { skipGlobalErrorToast: true },
    );
    assertScope(scope);
  } catch (error) {
    throw new LocalLearningReflectionError(file, { cause: error });
  }
}

/**
 * 学習先がローカルのフォルダなら、ローカル用サーバーで追加学習する（移植元 `addIfLocalFolder`）。
 * フォルダの種類は持たず都度取る（接続先を変えた直後に古い値を使わないため）。
 *
 * @param buildContent ローカルと決まってから学習する本文を作る
 * @param connection 操作を始めたときの接続先。`null` はクラウドの学習先で始めた操作
 * @returns ローカルなら追加したファイル、クラウドなら null
 */
export async function addIfLocalFolder(
  indexId: string,
  target: AdditionalLearningTarget,
  buildContent: () => Promise<File>,
  operationId: string,
  connection?: LocalLearningConnection | null,
  dispatch?: LearningRequestDispatch,
): Promise<FeedbackLearningFile | null> {
  const userId = useAuthStore.getState().user?.id;
  if (!userId) {
    useToastStore.getState().error(i18n.t('COMMON.MESSAGES.ERROR.GENERAL'));
    throw new Error('ログイン中のユーザーが取れないため、追加学習を送れません');
  }
  const scope = { tenantId: resolveTenantId(), userId };
  const folder = await fetchTrainingFolder(indexId);
  assertScope(scope);
  const local = folder.type === 'LOCAL';
  if (connection !== undefined && local !== (connection !== null)) {
    throw new Error('追加学習の前に学習先フォルダの種類が変わりました');
  }
  if (!local) return null;

  // 本文を作れない理由・本文取得の通信失敗は、作る側（各タブ・api-client）が案内している。
  // 下の catch の共通トーストを重ねないよう分けて作り、想定外の失敗だけ共通トーストを出す
  let content: File;
  try {
    content = await buildContent();
  } catch (error) {
    if (!isExplainedContentError(error)) {
      useToastStore.getState().error(i18n.t('COMMON.MESSAGES.ERROR.GENERAL'));
    }
    throw error;
  }
  let file: FeedbackLearningFile;
  try {
    file = await addFeedbackLearning(
      folder,
      target,
      userId,
      content,
      operationId,
      connection ?? undefined,
      dispatch,
    );
  } catch (error) {
    // HTTP のエラーは api-client の共通エラートーストが出す。接続先が取れないなど HTTP 以外の失敗は
    // どこにも表示されないため、ここで出す
    if (!(error instanceof ApiError) && !(error instanceof LocalLearningResultUnknownError)) {
      useToastStore.getState().error(i18n.t('COMMON.MESSAGES.ERROR.GENERAL'));
    }
    throw error;
  }
  if (file.operationId !== operationId || (connection && file.status !== 'ENABLE')) {
    throw new LocalLearningResultUnknownError(indexId, target);
  }
  if (!isCurrentScope(scope)) {
    throw new LocalLearningReflectionError(file, {
      cause: new Error('追加学習の処理中にログイン情報が変わりました'),
    });
  }
  // 操作の途中（接続先あり）なら、追加を確かめてから操作の側で記録する
  if (!connection) await reflectLearnedFile(target, file);
  return file;
}

/** 本文の作成で、案内を出し済みの失敗（送れない理由・通信エラー） */
function isExplainedContentError(error: unknown): boolean {
  return (
    error instanceof ApiError ||
    error instanceof LearningContentFetchError ||
    error instanceof CloudSourceError ||
    error instanceof RoomLearningError
  );
}
