import i18n from 'i18next';
import { useToastStore } from '@/components/shared/toast-store';
import {
  ApiError,
  apiClient,
  resolveTenantId,
  type ApiRequestOptions,
  type QueryParams,
} from '@/lib/api-client';
import { API_PATHS } from '@/lib/constants/api-paths';
import type { PagedResponse } from '@/types/api-response.type';
import { useAuthStore } from '@/store/auth-store';
import type {
  AdditionalLearningTarget,
  FeedbackLearningFile,
  LearningRequestDispatch,
  LocalLearningConnection,
  LocalServerEndpoint,
  TrainingDataApiItem,
  TrainingDataFileApiResponse,
  TrainingDataFileFilter,
  TrainingFileUploadEntry,
} from '@/types/training-data.types';
import { normalizeTrainingDataFileListBody, type FileRow } from './training-data-api-normalize';
import { NotifiedError } from './local-server-call';
import { toSplitLength } from './training-data-chunk-size';
import {
  buildLocalServerUrl,
  toLocalFileListParams,
  toLocalFormData,
} from './local-training-api-helper';

// 移植元 training-data/services/local-training-api.service.ts
//
// ローカルの学習先フォルダのファイルはローカル用サーバーが持つ。クラウドの API サーバーはローカルのフォルダの
// ファイル操作を断るため、フォルダの接続先（LOCAL_SERVER）の URL に直接送る。
// ローカル用サーバーは Waha! のジョブで学習するため、フォルダに登録したサービス名も一緒に送る。

/** ローカル用サーバーの API キーを送るヘッダー */
const LOCAL_SERVER_AUTH_HEADER = 'X-Server-Auth-Key';

/** ローカルのファイルを更新するときに送る項目（移植元 `UpdateFileDto`） */
export interface LocalFileUpdate {
  displayName?: string;
  reference?: string;
  /** 画面の値（プリセットのキーか数値）。送るときに `splitLength` の数値にする */
  splitLength?: string;
}

/** 接続先の URL と、ローカル用サーバーへ付ける認証ヘッダー */
interface LocalServerTarget {
  url: (path: string) => string;
  options: ApiRequestOptions;
  /** 送り先の接続先。操作の途中で変わっていないかを比べる */
  connection: LocalLearningConnection;
}

/**
 * フォルダの接続先（URL と API キー）を、操作のたびにクラウドの API から取る。
 * 取り置かないのは、接続先を変えた直後に古い値で送らないため。
 * 取れないときは、クラウドにもローカル用サーバーにも送らず失敗させる。
 */
async function resolveLocalServer(folder: TrainingDataApiItem): Promise<LocalServerTarget> {
  const endpointId = folder.localServerEndpointId;
  if (!endpointId) {
    throw new Error('ローカルの学習先フォルダに接続先が登録されていません');
  }
  const server = await apiClient.get<Partial<LocalServerEndpoint>>(
    API_PATHS.LOCAL_SERVER.ENDPOINT(endpointId),
  );
  if (!server.endpoint || !server.apiKey) {
    throw new Error('ローカル用サーバーの URL または API キーを取得できませんでした');
  }
  const { endpoint, apiKey } = server;
  const base = new URL(buildLocalServerUrl(endpoint, '.'));
  return {
    connection: {
      endpointId,
      url: base.origin + base.pathname,
      add: folder.add,
      delete: folder.delete,
    },
    url: (path) => buildLocalServerUrl(endpoint, path),
    options: {
      headers: { [LOCAL_SERVER_AUTH_HEADER]: apiKey },
      // ローカル用サーバーの 401（API キーの誤りなど）で、クラウドのログインを切らない
      skipSessionInvalidation: true,
    },
  };
}

/** 移植元 `LocalTrainingApiService.listFiles` */
export async function listLocalFiles(
  folder: TrainingDataApiItem,
  filter: TrainingDataFileFilter,
): Promise<TrainingDataFileApiResponse> {
  const server = await resolveLocalServer(folder);
  const raw = await apiClient.get<PagedResponse<FileRow>>(
    server.url(API_PATHS.LOCAL_SERVER.FILES(folder.id)),
    { ...server.options, params: { ...toLocalFileListParams(filter) } as QueryParams },
  );
  return normalizeTrainingDataFileListBody(raw);
}

/** 移植元 `LocalTrainingApiService.addFiles`。1 件ずつ順に送る（ファイルが無い行は空のファイルを送る） */
export async function addLocalFiles(
  folder: TrainingDataApiItem,
  entries: TrainingFileUploadEntry[],
  userId: string,
): Promise<void> {
  const server = await resolveLocalServer(folder);
  for (const entry of entries) {
    const file =
      entry.file ?? new File([], entry.displayName, { type: 'application/octet-stream' });
    await apiClient.post(
      server.url(API_PATHS.LOCAL_SERVER.FILES(folder.id)),
      toLocalFormData({
        file,
        name: file.name,
        displayName: entry.displayName,
        reference: entry.reference,
        splitLength: toSplitLength(entry.chunkSize),
        userId,
        creationServiceName: folder.add,
      }),
      server.options,
    );
  }
}

/**
 * 移植元 `LocalTrainingApiService.updateFile`。
 * ローカル用サーバーは、ファイルが付いていれば作り直し（削除してから追加）、無ければ表示名と参照のリンクだけを変える。
 * 学習の ON / OFF（status）は受け付けない。
 */
export async function updateLocalFile(
  folder: TrainingDataApiItem,
  fileId: string,
  dto: LocalFileUpdate,
  userId: string,
  file?: File,
): Promise<void> {
  // 差し替えはローカル用サーバーで作り直し（削除してから追加）になり、分割長が無いと Waha! に渡らない（NAW-1478）
  const splitLength = toSplitLength(dto.splitLength);
  if (file && file.size > 0 && splitLength === undefined) {
    useToastStore.getState().error(i18n.t('LEARNING_DATA.EDIT_DATA_INVALID_SPLIT_LENGTH'));
    throw new NotifiedError('分割長が指定されていないか、不正です。');
  }

  const server = await resolveLocalServer(folder);
  await apiClient.patch(
    server.url(API_PATHS.LOCAL_SERVER.FILE(folder.id, fileId)),
    toLocalFormData({
      file,
      name: file?.name,
      displayName: dto.displayName,
      reference: dto.reference,
      splitLength,
      userId,
      creationServiceName: folder.add,
      deletionServiceName: folder.delete,
    }),
    server.options,
  );
}

/**
 * 移植元 `LocalTrainingApiService.deleteFiles`。1 件ずつの削除を同時に送る。
 * ローカル用サーバーは物理削除で消す（論理削除の `false` を送ると、消したはずのファイルが残る）。
 * 削除の途中経過はブラウザーに残し、結果が分からなかったものは次の削除・再試行で削除結果を照会してから、
 * クラウドの一覧へ削除を記録する（NAW-1415）。
 *
 * 全件の結果が出そろってから返す。1 件が先に失敗しても、残りの削除の完了を待たずに返すと、
 * 呼び出し側が一覧を読み直した時点で、まだ削除中のファイルが残って見えるため。失敗があれば最初の失敗を投げる。
 */
export async function deleteLocalFiles(
  folder: TrainingDataApiItem,
  fileIds: string[],
): Promise<void> {
  const scope = currentScope();
  const server = await resolveLocalServer(folder);
  assertScope(scope);
  const results = await Promise.allSettled(
    fileIds.map((fileId) =>
      deleteAndRecord(
        folder,
        fileId,
        scope,
        server,
        async () => {
          await apiClient.delete(server.url(API_PATHS.LOCAL_SERVER.FILE_DELETION(folder.id, fileId)), {
            ...server.options,
            body: { deletionServiceName: folder.delete, physicalDelete: true },
          });
        },
        'file',
      ),
    ),
  );
  const firstFailure = results.find((result) => result.status === 'rejected');
  if (firstFailure) throw firstFailure.reason;
}

/** 移植元 `LocalTrainingApiService.syncFolder` */
export async function syncLocalFolder(folder: TrainingDataApiItem, userId: string): Promise<void> {
  const server = await resolveLocalServer(folder);
  await apiClient.post(
    server.url(API_PATHS.LOCAL_SERVER.SYNC(folder.id)),
    { userId, syncServiceName: folder.get },
    server.options,
  );
}

// ─── フィードバックの追加学習（NAW-1415・NAW-1418） ─────────────────────────

/** 移植元 `LocalLearningDeletionReflectionError`。ローカルでは削除済みだが、クラウドの一覧へ記録できなかった */
export class LocalLearningDeletionReflectionError extends Error {
  /** 元の失敗（tsconfig の lib に Error の cause が無いため自前で持つ） */
  readonly cause: unknown;
  readonly indexId: string;
  readonly fileId: string;

  constructor(indexId: string, fileId: string, options?: { cause?: unknown }) {
    super('ローカル用サーバーでは削除済みですが、一覧への反映に失敗しました。再試行してください。');
    this.cause = options?.cause;
    this.name = 'LocalLearningDeletionReflectionError';
    this.indexId = indexId;
    this.fileId = fileId;
  }
}

/** 移植元 `LocalLearningResultUnknownError`。ローカル用サーバーの追加学習の結果が分からない */
export class LocalLearningResultUnknownError extends Error {
  /** 元の失敗（tsconfig の lib に Error の cause が無いため自前で持つ） */
  readonly cause: unknown;
  readonly indexId: string;
  readonly target: AdditionalLearningTarget;

  constructor(indexId: string, target: AdditionalLearningTarget, options?: { cause?: unknown }) {
    super('ローカル用サーバーの追加学習結果を確認できませんでした');
    this.cause = options?.cause;
    this.name = 'LocalLearningResultUnknownError';
    this.indexId = indexId;
    this.target = target;
  }
}

/** 操作を始めたときのログイン（テナントとユーザー）。途中で変わったら送らない */
interface LocalTrainingScope {
  tenantId: string;
  userId: string;
}

/** 削除を送ったが、クラウドの一覧への記録が済んでいないもの（移植元 `PendingDeletion`） */
interface PendingDeletion {
  /** ローカル用サーバーで削除済みと確かめたか */
  confirmed: boolean;
  target?: AdditionalLearningTarget;
  retryOperation?: 'file' | 'feedback-learning';
  connection?: LocalLearningConnection;
}

/** 削除結果を確かめられないまま再送してよい失敗（送る前に断られた）の HTTP ステータス */
const DEFINITELY_REJECTED_DELETE_STATUSES = [400, 401, 403, 404];

/** 学習ファイルの操作 ID（ハイフンなしの UUID） */
const OPERATION_ID_PATTERN = /^[0-9a-f]{32}$/;

function currentScope(): LocalTrainingScope {
  const userId = useAuthStore.getState().user?.id;
  if (!userId) throw new Error('ログイン中のユーザーが取れません');
  return { tenantId: resolveTenantId(), userId };
}

function assertScope(scope: LocalTrainingScope): void {
  if (scope.tenantId !== resolveTenantId() || scope.userId !== useAuthStore.getState().user?.id) {
    throw new Error('学習データの処理中にログイン情報が変わりました');
  }
}

/** 移植元 `isSameLocalLearningConnection`。追加なら追加のサービス、削除なら削除のサービスまで同じか */
export function isSameLocalLearningConnection(
  left: LocalLearningConnection | undefined,
  right: LocalLearningConnection | undefined,
  operation: 'add' | 'delete',
): boolean {
  return (
    !!left &&
    !!right &&
    left.endpointId === right.endpointId &&
    left.url === right.url &&
    left[operation] === right[operation]
  );
}

function assertLearningConnection(
  server: LocalServerTarget,
  expected: LocalLearningConnection | undefined,
  operation: 'add' | 'delete',
): void {
  if (expected && !isSameLocalLearningConnection(server.connection, expected, operation)) {
    throw new Error('ローカル用サーバーの接続先またはサービスが変わりました');
  }
}

function sameLearningTarget(
  left: AdditionalLearningTarget | undefined,
  right: AdditionalLearningTarget | undefined,
): boolean {
  if (!left || !right) return true;
  if ('feedbackId' in left) return 'feedbackId' in right && left.feedbackId === right.feedbackId;
  return 'roomId' in right && left.roomId === right.roomId;
}

/** ローカル用サーバーの学習ファイルを検証して取り出す。形が違えば結果不明として扱えるよう例外にする */
export function normalizeFeedbackLearningFile(
  value: unknown,
  indexId: string,
): FeedbackLearningFile {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    throw new Error('ローカル用サーバーから学習ファイル情報を取得できませんでした');
  }
  const { id, indexId: returnedIndexId, createdAt, status, operationId } = value as Record<
    string,
    unknown
  >;
  if (
    typeof id !== 'string' ||
    !id ||
    returnedIndexId !== indexId ||
    typeof createdAt !== 'string' ||
    Number.isNaN(Date.parse(createdAt)) ||
    (status !== undefined && status !== 'ENABLE' && status !== 'DISABLE') ||
    (operationId !== undefined &&
      (typeof operationId !== 'string' || !OPERATION_ID_PATTERN.test(operationId)))
  ) {
    throw new Error('ローカル用サーバーの学習ファイル情報が正しくありません');
  }
  return {
    id,
    indexId,
    createdAt,
    ...(status ? { status } : {}),
    ...(operationId ? { operationId } : {}),
  };
}

function normalizeFeedbackLearningFiles(value: unknown, indexId: string): FeedbackLearningFile[] {
  if (!Array.isArray(value)) {
    throw new Error('ローカル用サーバーから学習ファイル一覧を取得できませんでした');
  }
  return value.map((file) => normalizeFeedbackLearningFile(file, indexId));
}

/** 移植元 `LocalTrainingApiService.learningConnection`。フォルダの今の接続先 */
export async function learningConnection(
  folder: TrainingDataApiItem,
): Promise<LocalLearningConnection> {
  const scope = currentScope();
  const server = await resolveLocalServer(folder);
  assertScope(scope);
  return server.connection;
}

/** 移植元 `LocalTrainingApiService.listFeedbackLearningFiles`。対象に紐づくローカルの学習ファイル */
export async function listFeedbackLearningFiles(
  folder: TrainingDataApiItem,
  target: AdditionalLearningTarget,
  expectedConnection?: LocalLearningConnection,
): Promise<FeedbackLearningFile[]> {
  const scope = currentScope();
  const server = await resolveLocalServer(folder);
  assertScope(scope);
  assertLearningConnection(server, expectedConnection, 'add');
  const files = await apiClient.get<unknown>(
    server.url(API_PATHS.LOCAL_SERVER.FEEDBACK_LEARNING_FILES(folder.id)),
    { ...server.options, params: { ...target } },
  );
  assertScope(scope);
  return normalizeFeedbackLearningFiles(files, folder.id);
}

/**
 * 移植元 `LocalTrainingApiService.addFeedbackLearning`。操作 ID 付きでローカル用サーバーへ追加学習する。
 * 送る直前に `dispatch` で操作の排他を取る。応答が学習ファイルの形でなければ結果不明にする
 */
export async function addFeedbackLearning(
  folder: TrainingDataApiItem,
  target: AdditionalLearningTarget,
  userId: string,
  content: File,
  operationId: string,
  expectedConnection?: LocalLearningConnection,
  dispatch?: LearningRequestDispatch,
): Promise<FeedbackLearningFile> {
  const scope = currentScope();
  if (scope.userId !== userId) throw new Error('ログイン中のユーザーが変わりました');
  const server = await resolveLocalServer(folder);
  assertScope(scope);
  assertLearningConnection(server, expectedConnection, 'add');
  const body = toLocalFormData({
    creationServiceName: folder.add,
    feedbackId: 'feedbackId' in target ? target.feedbackId : undefined,
    roomId: 'roomId' in target ? target.roomId : undefined,
    userId,
    content,
  });
  const send = () => {
    assertScope(scope);
    return apiClient.post<unknown>(
      server.url(API_PATHS.LOCAL_SERVER.FEEDBACK_LEARNING_ADDITION(folder.id, operationId)),
      body,
      server.options,
    );
  };
  const receipt = await (dispatch ? dispatch(send) : send());
  try {
    assertScope(scope);
    return normalizeFeedbackLearningFile(receipt, folder.id);
  } catch (error) {
    throw new LocalLearningResultUnknownError(folder.id, target, { cause: error });
  }
}

/**
 * 移植元 `LocalTrainingApiService.deleteFeedbackLearningFile`。ローカル用サーバーで学習ファイルを削除し、
 * クラウドの一覧へ削除を記録する。削除の途中経過はブラウザーに残し、再試行では削除結果を照会してから続ける
 */
export async function deleteFeedbackLearningFile(
  folder: TrainingDataApiItem,
  fileId: string,
  target: AdditionalLearningTarget,
  expectedConnection?: LocalLearningConnection,
): Promise<void> {
  const scope = currentScope();
  const key = deletionReflectionKey(scope, folder, fileId);
  const pending = readDeletion(key);
  if (pending?.confirmed) {
    if (!sameLearningTarget(pending.target, target)) {
      throw new Error('削除対象のフィードバックが前回の操作と一致しません');
    }
    await reflectDeletedInScope(folder, fileId, scope, {
      ...pending,
      target: pending.target ?? target,
    });
    return;
  }
  const server = await resolveLocalServer(folder);
  assertLearningConnection(server, expectedConnection, 'delete');
  await deleteAndRecord(
    folder,
    fileId,
    scope,
    server,
    async () => {
      await apiClient.delete(
        server.url(API_PATHS.LOCAL_SERVER.FEEDBACK_LEARNING_FILE_DELETION(folder.id, fileId)),
        { ...server.options, body: { deletionServiceName: folder.delete, ...target } },
      );
    },
    'feedback-learning',
    target,
  );
}

/**
 * 移植元 `LocalTrainingApiService.pendingDeletionIds`。
 * 削除を送ったが、クラウドの一覧への記録が済んでいないファイルの ID（ログイン中のテナント・ユーザーの分だけ）
 */
export function listPendingDeletionIds(folder: TrainingDataApiItem): string[] {
  const userId = useAuthStore.getState().user?.id;
  if (!userId) return [];
  const prefix = deletionReflectionKey({ tenantId: resolveTenantId(), userId }, folder, '');
  return Object.keys(localStorage)
    .filter((key) => key.startsWith(prefix))
    .map((key) => decodeURIComponent(key.slice(prefix.length)));
}

/**
 * 移植元 `LocalTrainingApiService.reflectDeletedLearningFile`。
 * ローカル用サーバーで削除済みなのに一覧に残っているファイルの削除を、クラウドの一覧へ記録し直す
 */
export async function reflectDeletedLearningFile(
  folder: TrainingDataApiItem,
  fileId: string,
  target?: AdditionalLearningTarget,
  expectedConnection?: LocalLearningConnection,
): Promise<void> {
  const scope = currentScope();
  const previous = readDeletion(deletionReflectionKey(scope, folder, fileId));
  if (previous?.target && target && !sameLearningTarget(previous.target, target)) {
    throw new Error('削除対象のフィードバックが前回の操作と一致しません');
  }
  if (
    !previous?.confirmed &&
    expectedConnection &&
    previous?.connection &&
    !isSameLocalLearningConnection(previous.connection, expectedConnection, 'delete')
  ) {
    throw new Error('削除の接続先が前回の操作と一致しません');
  }
  await reflectDeletedInScope(folder, fileId, scope, {
    ...previous,
    confirmed: previous?.confirmed ?? false,
    target: previous?.target ?? target,
    connection: previous ? previous.connection : expectedConnection,
  });
}

async function reflectDeletedInScope(
  folder: TrainingDataApiItem,
  fileId: string,
  scope: LocalTrainingScope,
  record: PendingDeletion,
): Promise<void> {
  const key = deletionReflectionKey(scope, folder, fileId);
  if (!record.confirmed) {
    const deleted = await readLocalDeletionStatus(folder, fileId, scope, record);
    if (!deleted) {
      useToastStore.getState().error(i18n.t('LEARNING_DATA.FEEDBACK_LEARNING_DELETE_UNKNOWN'));
      throw new Error('ローカル用サーバーで削除結果を確認できません');
    }
  }
  saveDeletion(key, { ...record, confirmed: true });
  try {
    assertScope(scope);
    await apiClient.delete<void>(API_PATHS.ADMIN.FEEDBACK_LEARNING_FILES.LOCAL(folder.id, fileId), {
      skipGlobalErrorToast: true,
      ...(record.target ? { params: { ...record.target } } : {}),
    });
    assertScope(scope);
    saveDeletion(key, null);
  } catch (error) {
    useToastStore
      .getState()
      .error(i18n.t('LEARNING_DATA.FEEDBACK_LEARNING_DELETE_REFLECTION_FAILED'));
    throw new LocalLearningDeletionReflectionError(folder.id, fileId, { cause: error });
  }
}

async function deleteAndRecord(
  folder: TrainingDataApiItem,
  fileId: string,
  scope: LocalTrainingScope,
  server: LocalServerTarget,
  deleteLocal: () => Promise<void>,
  retryOperation: PendingDeletion['retryOperation'],
  target?: AdditionalLearningTarget,
): Promise<void> {
  const key = deletionReflectionKey(scope, folder, fileId);
  const previous = readDeletion(key);
  if (previous) {
    if (!sameLearningTarget(previous.target, target)) {
      throw new Error('削除対象が前回の操作と一致しません');
    }
    if (!previous.confirmed) {
      const deleted = await readLocalDeletionStatus(folder, fileId, scope, previous, server);
      if (!deleted) {
        if (previous.retryOperation !== retryOperation) {
          useToastStore.getState().error(i18n.t('LEARNING_DATA.FEEDBACK_LEARNING_DELETE_UNKNOWN'));
          throw new Error('以前のローカル削除の結果が未確定です');
        }
        await deleteAndKeepPending(key, scope, deleteLocal, previous, false);
      } else {
        saveDeletion(key, { ...previous, confirmed: true });
      }
    }
    await reflectDeletedInScope(folder, fileId, scope, {
      ...previous,
      confirmed: true,
      target: previous.target ?? target,
    });
    return;
  }
  assertScope(scope);
  const operation: PendingDeletion = {
    confirmed: false,
    target,
    retryOperation,
    connection: server.connection,
  };
  saveDeletion(key, operation);
  await deleteAndKeepPending(key, scope, deleteLocal, operation, true);
  await reflectDeletedInScope(folder, fileId, scope, { ...operation, confirmed: true });
}

async function deleteAndKeepPending(
  key: string,
  scope: LocalTrainingScope,
  deleteLocal: () => Promise<void>,
  operation: PendingDeletion,
  clearOnDefinitelyRejected: boolean,
): Promise<void> {
  try {
    assertScope(scope);
    await deleteLocal();
  } catch (error) {
    // 送る前に断られたと分かる失敗だけは、記録を消して最初からやり直せるようにする
    if (
      clearOnDefinitelyRejected &&
      error instanceof ApiError &&
      DEFINITELY_REJECTED_DELETE_STATUSES.includes(error.status)
    ) {
      saveDeletion(key, null);
    }
    throw error;
  }
  // ログインが変わっていても、削除結果は開始時のキーに残す
  saveDeletion(key, { ...operation, confirmed: true });
}

async function readLocalDeletionStatus(
  folder: TrainingDataApiItem,
  fileId: string,
  scope: LocalTrainingScope,
  record: PendingDeletion,
  server?: LocalServerTarget,
): Promise<boolean> {
  const target = server ?? (await resolveLocalServer(folder));
  assertScope(scope);
  if (record.target && !record.connection) {
    throw new Error('削除を送信したローカル用サーバーを確認できません');
  }
  assertLearningConnection(target, record.connection, 'delete');
  const deleted = await apiClient.get<unknown>(
    target.url(API_PATHS.LOCAL_SERVER.FILE_DELETION_STATUS(folder.id, fileId)),
    target.options,
  );
  assertScope(scope);
  if (typeof deleted !== 'boolean') throw new Error('ローカル削除の結果が不正です');
  return deleted;
}

function readDeletion(key: string): PendingDeletion | null {
  const stored = localStorage.getItem(key);
  return stored ? (JSON.parse(stored) as PendingDeletion) : null;
}

function saveDeletion(key: string, operation: PendingDeletion | null): void {
  if (operation) localStorage.setItem(key, JSON.stringify(operation));
  else localStorage.removeItem(key);
}

function deletionReflectionKey(
  scope: LocalTrainingScope,
  folder: TrainingDataApiItem,
  fileId: string,
): string {
  return (
    'pending-learning-deletion:' +
    [scope.tenantId, scope.userId, folder.id, fileId].map(encodeURIComponent).join(':')
  );
}
