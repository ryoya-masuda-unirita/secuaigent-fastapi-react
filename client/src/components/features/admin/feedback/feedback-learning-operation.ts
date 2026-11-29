import i18n from 'i18next';
import {
  deleteFeedbackLearningFile,
  isSameLocalLearningConnection,
  learningConnection,
  listFeedbackLearningFiles,
  LocalLearningResultUnknownError,
  reflectDeletedLearningFile,
} from '@/components/features/admin/training-data/local-training-api';
import {
  indexRowToApiItem,
  type IndexRow,
} from '@/components/features/admin/training-data/training-data-api-normalize';
import { useToastStore } from '@/components/shared/toast-store';
import { fetchTrainingFolder } from '@/hooks/use-training-data-detail';
import { ApiError, apiClient, resolveTenantId } from '@/lib/api-client';
import { API_PATHS } from '@/lib/constants/api-paths';
import { fetchAllPages, totalElementsOf } from '@/lib/utils/fetch-all-pages';
import { useAuthStore } from '@/store/auth-store';
import type { PagedResponse } from '@/types/api-response.type';
import type {
  AdditionalLearningTarget,
  FeedbackLearningFile,
  LearningRequestDispatch,
  LocalLearningConnection,
  TrainingDataApiItem,
} from '@/types/training-data.types';
import { LocalLearningReflectionError, reflectLearnedFile } from './feedback-local-learning';

// 移植元 feedback-list/services/feedback-learning-operation.service.ts（NAW-1418・NAW-1419）
//
// 追加学習・学習先の変更・解除を 1 つの「操作」として扱う。送った結果が分からなくても二重に登録しないよう、
// 操作ごとに操作 ID を発行し、途中の段階をブラウザー（localStorage）に残す。開き直したときや別のタブからも、
// 同じ操作 ID で結果を照会してから続きを行う。同じ対象を同時に操作しないよう navigator.locks で排他する。
// 変更は「新しい学習先への追加を確かめてから旧データを削除する」順にし、追加が確かめられないうちは旧データを残す。

/** 学習ファイルを特定するキー。ローカルのファイルは、見つけたときの接続先も持つ */
export type LearningFileKey = Pick<FeedbackLearningFile, 'id' | 'indexId'> & {
  connection?: LocalLearningConnection;
};

/** 確認した学習データが、確定までの間に変わった（ダイアログで確認し直させる） */
export class LearningTargetsChangedError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'LearningTargetsChangedError';
  }
}

/** 複数の処理の失敗をまとめたもの（tsconfig の lib に `AggregateError` が無いため自前で持つ） */
export class LearningErrors extends Error {
  readonly errors: unknown[];

  constructor(errors: unknown[], message: string) {
    super(message);
    this.name = 'LearningErrors';
    this.errors = errors;
  }
}

/** 別のタブ・選び直しで、この操作が終わった */
class LearningOperationEndedError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'LearningOperationEndedError';
  }
}

/** 学習先へ追加学習を送る関数。ローカルなら追加したファイル、クラウドなら受領した学習ファイルを返す */
export type AddLearning = (
  indexId: string,
  operationId: string,
  connection?: LocalLearningConnection | null,
  dispatch?: LearningRequestDispatch,
) => Promise<FeedbackLearningFile | void>;

/**
 * 途中の操作。段階は次の順に進む。
 * prepare（対象の確認）→ add（送信前）→ verify-add（送った・結果確認中）→ reflect-add（ローカルの記録中）
 * → delete（旧データの削除中）→ confirm-delete（削除対象が変わった・再確認待ち）
 */
interface PendingOperation {
  /** 学習先が無かった行への追加（旧データを消さない） */
  additionOnly: boolean;
  operationId: string;
  /** 新しい学習先。null は解除 */
  destinationIndexId: string | null;
  /** 削除が残っている旧データ */
  remaining: LearningFileKey[];
  phase: 'prepare' | 'add' | 'verify-add' | 'reflect-add' | 'delete' | 'confirm-delete';
  retryWithSameOperationId?: boolean;
  /** サーバー側の後片付けが未完了（クラウドの 503 `LEARNING_OPERATION_CLEANUP_PENDING`） */
  cleanupPending?: boolean;
  added?: FeedbackLearningFile;
  /** 追加を送った接続先。null はクラウド、undefined は未決定 */
  destinationConnection?: LocalLearningConnection | null;
  /** 削除を送ったが、消えたのを確かめていない旧データ */
  sentDeletes?: LearningFileKey[];
}

/** 結果が分からないまま選び直した追加（後で結果を照会して片付ける） */
interface DetachedAddition {
  operationId: string;
  indexId: string;
  connection?: LocalLearningConnection | null;
  added?: FeedbackLearningFile;
}

interface OperationState {
  pending: PendingOperation | null;
  detached: DetachedAddition[];
}

interface LearningFiles {
  folders: Map<string, TrainingDataApiItem>;
  connections: Map<string, LocalLearningConnection>;
  files: FeedbackLearningFile[];
}

/** クラウドの操作の状態（server `FeedbackLearningOperationStateResponse.state`） */
export type CloudOperationState =
  | 'UNOBSERVED'
  | 'RUNNING'
  | 'UNKNOWN'
  | 'LEGACY_UNKNOWN'
  | 'RETRYABLE'
  | 'CLEANUP_PENDING'
  | 'SUCCEEDED'
  | 'CLOSED';

/** 学習先フォルダの一覧を取る 1 ページの件数（移植元と同じ） */
const FOLDER_PAGE_SIZE = 100;
const STORAGE_PREFIX = 'pending-feedback-learning';
/** 送る前に断られたと分かる HTTP ステータス（同じ操作 ID で送り直さずに終える） */
const REJECTED_BEFORE_ADDITION_STATUSES = [400, 401, 403, 404, 413, 415, 429];
const HTTP_UNPROCESSABLE = 422;
const HTTP_SERVICE_UNAVAILABLE = 503;
const CLEANUP_PENDING_MESSAGE = 'LEARNING_OPERATION_CLEANUP_PENDING';

const PATHS = API_PATHS.ADMIN.FEEDBACK_LEARNING_FILES;

// ─── 状態の変化の通知（移植元の `revision` signal） ─────────────────────────

const listeners = new Set<() => void>();
let revision = 0;

function bumpRevision(): void {
  revision += 1;
  for (const listener of listeners) listener();
}

/** 操作の状態が変わったら呼ぶ関数を登録する（`useSyncExternalStore` 用）。解除する関数を返す */
export function subscribeLearningOperations(listener: () => void): () => void {
  if (listeners.size === 0) window.addEventListener('storage', onStorage);
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) window.removeEventListener('storage', onStorage);
  };
}

/** 状態の版。変わるたびに増える */
export function learningOperationRevision(): number {
  return revision;
}

// 別のタブで操作が進んだら、こちらの表示も読み直す
function onStorage({ key }: StorageEvent): void {
  if (key === null || key.startsWith(`["${STORAGE_PREFIX}",`)) bumpRevision();
}

// ─── 公開する操作 ─────────────────────────────────────────

/** 学習先ごとの、対象に紐づく学習データ（解除・変更で削除する件数の案内に使う） */
export interface LearningFileSummary {
  indexId: string;
  name: string;
  count: number;
  fileIds: string[];
  connection?: LocalLearningConnection;
}

/** 移植元 `describe`。対象に紐づく学習データを学習先ごとにまとめる */
export async function describe(target: AdditionalLearningTarget): Promise<LearningFileSummary[]> {
  const { files, folders, connections } = await findFiles(target);
  const pending = read(operationKey(target)).pending;
  // 再確認待ちの変更で追加済みのファイルは、削除する件数に数えない
  const retained = pending?.phase === 'confirm-delete' ? pending.added : null;
  const idsByFolder = new Map<string, string[]>();
  for (const file of files) {
    if (retained && sameFile(file, retained)) continue;
    const ids = idsByFolder.get(file.indexId) ?? [];
    ids.push(file.id);
    idsByFolder.set(file.indexId, ids);
  }
  return [...idsByFolder].map(([indexId, fileIds]) => {
    const folder = folders.get(indexId);
    if (!folder) throw new Error('学習データのフォルダを確認できません');
    const connection = connections.get(indexId);
    return {
      indexId,
      name: folder.name,
      count: fileIds.length,
      fileIds,
      ...(connection && { connection }),
    };
  });
}

/**
 * 移植元 `execute`。学習先の追加・変更・解除を実行する（途中の操作があれば、その続きを行う）。
 *
 * @param destinationIndexId 新しい学習先。null は解除
 * @param confirmedFiles ダイアログで確認した削除対象。null は追加だけ（旧データを消さない）
 * @param expectedOperationId ダイアログを開いたときの途中の操作。違えば別のタブで状態が変わった
 */
export async function execute(
  target: AdditionalLearningTarget,
  destinationIndexId: string | null,
  add: AddLearning,
  confirmedFiles: readonly LearningFileKey[] | null,
  expectedOperationId?: string | null,
): Promise<void> {
  const key = operationKey(target);
  const expected =
    expectedOperationId === undefined
      ? read(key).pending?.operationId
      : (expectedOperationId ?? undefined);
  const operation = await changeState(key, (state) => {
    assertScope(target, key);
    const pending = state.pending;
    if (pending?.operationId !== expected) {
      if (
        expectedOperationId === undefined &&
        !expected &&
        pending?.destinationIndexId === destinationIndexId
      ) {
        throw new Error('学習先を処理中です');
      }
      throw new LearningOperationEndedError('前の操作の状態が変わりました');
    }
    if (destinationIndexId && state.detached.some((entry) => entry.indexId === destinationIndexId)) {
      throw new Error('追加結果を確認できない学習先です');
    }
    if (pending?.destinationIndexId === destinationIndexId) return pending;
    if (pending && (!['add', 'prepare'].includes(pending.phase) || pending.added)) {
      notify('LEARNING_OPERATION_PENDING');
      throw new Error('学習先の前回の処理を完了してください');
    }
    state.pending = {
      additionOnly: confirmedFiles === null,
      destinationIndexId,
      operationId: crypto.randomUUID().replace(/-/g, ''),
      phase: 'prepare',
      remaining: [],
      retryWithSameOperationId: true,
    };
    return state.pending;
  });
  await withActiveOperation(key, operation.operationId, () => {
    assertPending(target, key, operation);
    return continueOperation(target, key, operation, confirmedFiles, add);
  });
}

/** 途中の操作の学習先。undefined は途中の操作なし、null は解除の途中 */
export function pendingDestination(target: AdditionalLearningTarget): string | null | undefined {
  return read(operationKey(target)).pending?.destinationIndexId;
}

export function pendingOperationId(target: AdditionalLearningTarget): string | undefined {
  return read(operationKey(target)).pending?.operationId;
}

export function isPending(
  target: AdditionalLearningTarget,
  destinationIndexId: string | null,
): boolean {
  return pendingDestination(target) === destinationIndexId;
}

/** 追加を送ったが結果が分からない（旧データを残して選び直せる） */
export function resultUncertain(target: AdditionalLearningTarget): boolean {
  return canDetach(read(operationKey(target)).pending);
}

export function canChooseAgainFor(target: AdditionalLearningTarget): boolean {
  return canChooseAgain(read(operationKey(target)).pending);
}

/** 変更の途中で削除対象が変わり、確認し直す必要がある */
export function requiresReconfirmation(target: AdditionalLearningTarget): boolean {
  return read(operationKey(target)).pending?.phase === 'confirm-delete';
}

/** 追加は済み、旧データの削除が残っている */
export function isFinishingMove(target: AdditionalLearningTarget): boolean {
  const operation = read(operationKey(target)).pending;
  return (
    !!operation?.added && (operation.phase === 'delete' || operation.phase === 'confirm-delete')
  );
}

/** サーバー側の後片付けが未完了のクラウドの学習先 */
export function cleanupPendingDestination(target: AdditionalLearningTarget): string | null {
  return cloudCleanupDestination(read(operationKey(target)).pending);
}

/** 移植元 `closePendingCleanup`。後片付けが未完了のクラウドの操作をクローズし、選び直せるようにする */
export async function closePendingCleanup(
  target: AdditionalLearningTarget,
  expectedOperationId: string,
): Promise<void> {
  const key = operationKey(target);
  await withActiveOperation(key, expectedOperationId, async () => {
    assertScope(target, key);
    const pending = read(key).pending;
    const destination = cloudCleanupDestination(pending);
    if (!pending || pending.operationId !== expectedOperationId || !destination) {
      throw new LearningOperationEndedError('前の操作の状態が変わりました');
    }
    const state = await closeCloudOperation(target, destination, expectedOperationId);
    if (state !== 'CLOSED' && state !== 'SUCCEEDED') {
      throw new Error('前の学習処理の後片付けが完了していません');
    }
    await savePending(target, key, pending, null);
  });
}

export function hasDetached(target: AdditionalLearningTarget): boolean {
  return read(operationKey(target)).detached.length > 0;
}

/** 結果が分からないまま選び直した学習先（結果が分かるまで選ばせない） */
export function isBlockedDestination(target: AdditionalLearningTarget, indexId: string): boolean {
  return read(operationKey(target)).detached.some((entry) => entry.indexId === indexId);
}

/** 移植元 `detach`。結果が分からない操作を切り離し、旧データを残したまま選び直せるようにする */
export async function detach(
  target: AdditionalLearningTarget,
  expectedOperationId: string,
): Promise<void> {
  const key = operationKey(target);
  await changeState(key, (state) => {
    assertScope(target, key);
    const pending = state.pending;
    if (!pending || pending.operationId !== expectedOperationId || !canChooseAgain(pending)) {
      throw new LearningOperationEndedError('前の操作の状態が変わりました');
    }
    if (canDetach(pending)) {
      state.detached.push({
        operationId: pending.operationId,
        indexId: pending.destinationIndexId,
        connection: pending.destinationConnection,
        added: pending.added,
      });
    }
    state.pending = null;
  });
}

/** 移植元 `reconcileDetached`。切り離した追加の結果を照会し、分かったものを片付ける */
export async function reconcileDetached(
  target: AdditionalLearningTarget,
  close = false,
): Promise<void> {
  const key = operationKey(target);
  const results = await Promise.allSettled(
    read(key).detached.map((entry) => reconcileDetachedAddition(target, key, entry, close)),
  );
  const errors = results.flatMap((result) => (result.status === 'rejected' ? [result.reason] : []));
  if (errors.length) throw new LearningErrors(errors, '終了した追加操作の結果を確認できません');
}

// ─── 内部の処理 ─────────────────────────────────────────

async function withActiveOperation(
  key: string,
  id: string,
  run: () => Promise<void>,
): Promise<void> {
  // 排他できないブラウザーでは、二重に登録しないよう操作を始めない
  if (!navigator.locks) {
    notify('LEARNING_FOLDER_CHECK_FAILED');
    throw new Error('ブラウザーで学習先の操作を安全に開始できません');
  }
  await navigator.locks.request(`${key}:active:${id}`, { ifAvailable: true }, async (lock) => {
    if (!lock) throw new Error('学習先を処理中です');
    await run();
  });
}

async function continueOperation(
  target: AdditionalLearningTarget,
  key: string,
  operation: PendingOperation,
  confirmedFiles: readonly LearningFileKey[] | null,
  add: AddLearning,
): Promise<void> {
  const destination = operation.destinationIndexId;
  const lookupIndexId = operation.additionOnly ? (destination ?? undefined) : undefined;
  const firstSend = operation.phase === 'prepare';
  try {
    const initial = await findFiles(target, lookupIndexId);
    assertPending(target, key, operation);
    if (operation.phase === 'prepare') {
      if (confirmedFiles && !sameFileSet(fileKeys(initial), confirmedFiles)) {
        targetsChanged('確認した学習データが変わりました');
      }
      if (operation.additionOnly && destination) {
        // 学習先に既に学習データがあれば、送らずに記録だけ合わせる（前の操作が済んでいた）
        const existing = initial.files
          .filter(isActiveLearningFile)
          .sort(
            (left, right) =>
              Date.parse(right.createdAt) - Date.parse(left.createdAt) ||
              right.id.localeCompare(left.id),
          )[0];
        if (existing) {
          if (initial.connections.has(destination)) await reflectLearnedFile(target, existing);
          await savePending(target, key, operation, null);
          return;
        }
      }
      operation.remaining = operation.additionOnly ? [] : fileKeys(initial);
      operation.destinationConnection = destination
        ? (initial.connections.get(destination) ?? null)
        : undefined;
      operation.phase = destination ? 'add' : 'delete';
      await savePending(target, key, operation, operation);
    }

    if (destination) {
      const currentConnection = initial.connections.get(destination);
      if (!destinationMatches(operation, initial)) {
        if (operation.phase === 'delete' || operation.phase === 'confirm-delete') {
          await savePending(target, key, operation, null);
        } else if (operation.phase === 'add' || operation.phase === 'reflect-add') {
          operation.phase = 'verify-add';
          await savePending(target, key, operation, operation);
        }
        targetsChanged('追加操作の元の接続先を確認できません');
      }
      const canSend =
        operation.phase === 'add' &&
        (operation.destinationConnection !== undefined ||
          (await cloudState(target, destination, operation.operationId)) === 'RETRYABLE');
      if (
        canSend ||
        (operation.phase === 'verify-add' &&
          !operation.added &&
          operation.retryWithSameOperationId &&
          (await shouldRetry(target, operation, initial)))
      ) {
        if (operation.destinationConnection === undefined && currentConnection) {
          throw new Error('追加操作の元の接続先を確認できません');
        }
        await sendAddition(target, key, operation, destination, add, firstSend);
      }
      if (operation.phase !== 'delete' && operation.phase !== 'confirm-delete') {
        await confirmAddition(target, key, operation, lookupIndexId);
      }
    }

    await removeOldFiles(target, key, operation, lookupIndexId, confirmedFiles);
    const current = await findFiles(target, lookupIndexId);
    assertPending(target, key, operation);
    const confirmed = operation.added
      ? !!addedFile(operation, current) && (operation.additionOnly || current.files.length === 1)
      : current.files.length === 0;

    await savePending(target, key, operation, null);
    if (!confirmed) targetsChanged('学習データの処理中に対象が変わりました');
  } catch (error) {
    if (error instanceof LearningOperationEndedError || error instanceof LearningTargetsChangedError) {
      if (operation.phase === 'prepare' && !(error instanceof LearningOperationEndedError)) {
        await savePending(target, key, operation, null);
      }
      throw error;
    }
    if (operation.phase === 'prepare') {
      if (!(error instanceof ApiError)) notify('LEARNING_FOLDER_CHECK_FAILED');
      await savePending(target, key, operation, null);
    } else if (error instanceof LocalLearningReflectionError || operation.phase === 'reflect-add') {
      notify('LEARNING_REFLECTION_RETRY');
    } else if (operation.cleanupPending) {
      notify('LEARNING_CLEANUP_PENDING');
    } else if (
      operation.phase === 'verify-add' &&
      pendingOperationId(target) === operation.operationId
    ) {
      notify('LEARNING_RESULT_UNKNOWN');
    } else if (operation.phase === 'delete') {
      if (!operation.remaining.length) notify('LEARNING_FINAL_CHECK_RETRY');
      else notify(operation.destinationIndexId ? 'LEARNING_MOVE_RETRY' : 'LEARNING_REMOVE_RETRY');
    }
    throw error;
  }
}

async function shouldRetry(
  target: AdditionalLearningTarget,
  operation: PendingOperation,
  initial: LearningFiles,
): Promise<boolean> {
  const destination = operation.destinationIndexId;
  if (!destination) return false;
  if (operation.cleanupPending) return true;
  if (initial.connections.has(destination)) {
    return !!operation.destinationConnection && !addedFile(operation, initial);
  }
  const state = await cloudState(target, destination, operation.operationId);
  if (state === 'CLEANUP_PENDING') return true;
  return (
    !addedFile(operation, initial) &&
    (state === 'RETRYABLE' || (state === 'UNOBSERVED' && operation.destinationConnection === null))
  );
}

async function sendAddition(
  target: AdditionalLearningTarget,
  key: string,
  operation: PendingOperation,
  destination: string,
  add: AddLearning,
  firstSend: boolean,
): Promise<void> {
  // 送る前に「送った」を残す（送った直後にタブが閉じても、結果を照会してから続けるため）
  operation.phase = 'verify-add';
  await savePending(target, key, operation, operation);

  let requestSent = false;
  const dispatch: LearningRequestDispatch = async (send) => {
    const { response } = await navigator.locks.request(key, () => {
      assertPending(target, key, operation);
      requestSent = true;
      return { response: send() };
    });
    return response;
  };
  try {
    const receipt = await add(
      destination,
      operation.operationId,
      operation.destinationConnection,
      dispatch,
    );
    assertPending(target, key, operation);
    operation.cleanupPending = false;
    if (receipt && matchesAddition(receipt, operation, !!operation.destinationConnection)) {
      operation.added = receipt;
    }
    await savePending(target, key, operation, operation);
  } catch (error) {
    assertPending(target, key, operation);
    if (
      error instanceof LocalLearningReflectionError &&
      matchesAddition(error.receipt, operation, true)
    ) {
      operation.added = error.receipt;
      operation.phase = 'reflect-add';
    } else if (error instanceof ApiError && error.status === HTTP_UNPROCESSABLE) {
      operation.cleanupPending = false;
      operation.phase = 'add';
    } else if (isCleanupPendingResponse(error)) {
      operation.cleanupPending = true;
    } else if (
      isRejectedBeforeAddition(error, !firstSend || (requestSent && !(error instanceof ApiError)))
    ) {
      await savePending(target, key, operation, null);
      throw error;
    } else {
      // 結果が分からない。verify-add のまま、続きの照会で判断する
      return;
    }
    await savePending(target, key, operation, operation);
    throw error;
  }
}

async function confirmAddition(
  target: AdditionalLearningTarget,
  key: string,
  operation: PendingOperation,
  lookupIndexId: string | undefined,
): Promise<void> {
  const current = await findFiles(target, lookupIndexId);
  assertPending(target, key, operation);
  const file = addedFile(operation, current);
  if (!file) {
    if (operation.phase === 'reflect-add') {
      operation.phase = 'verify-add';
      await savePending(target, key, operation, operation);
    }
    throw new Error('追加した学習データを特定できません');
  }
  if (!operation.destinationConnection && !operation.added) {
    const state = await cloudState(target, file.indexId, operation.operationId);
    if (state === 'CLEANUP_PENDING') {
      operation.cleanupPending = true;
      await savePending(target, key, operation, operation);
      throw new Error('前の学習処理の後片付けが完了していません');
    }
  }
  operation.added = file;
  if (current.connections.has(file.indexId)) {
    operation.phase = 'reflect-add';
    await savePending(target, key, operation, operation);
    const folder = current.folders.get(file.indexId);
    if (
      !folder ||
      !isSameLocalLearningConnection(
        operation.destinationConnection ?? undefined,
        await learningConnection(folder),
        'add',
      )
    ) {
      throw new Error('追加操作の元の接続先を確認できません');
    }
    assertPending(target, key, operation);
    await reflectLearnedFile(target, file);
  }
  operation.phase = 'delete';
  await savePending(target, key, operation, operation);
}

async function reconcileDetachedAddition(
  target: AdditionalLearningTarget,
  key: string,
  entry: DetachedAddition,
  close: boolean,
): Promise<void> {
  const folder = await fetchTrainingFolder(entry.indexId);
  assertScope(target, key);
  if (folder.type === 'LOCAL') {
    if (!entry.connection) return;
    const files = await listFeedbackLearningFiles(folder, target, entry.connection);
    assertScope(target, key);
    const matching = files.filter(
      (file) =>
        file.indexId === entry.indexId &&
        file.operationId === entry.operationId &&
        file.status === 'ENABLE',
    );
    if (matching.length !== 1 || (entry.added && !sameFile(entry.added, matching[0]))) return;
    const stillDetached = await changeState(key, (state) => {
      assertScope(target, key);
      const current = state.detached.find((item) => item.operationId === entry.operationId);
      if (!current) return false;
      current.added = matching[0];
      return true;
    });
    if (!stillDetached) return;
    const actualConnection = await learningConnection(folder);
    assertScope(target, key);
    if (!isSameLocalLearningConnection(entry.connection, actualConnection, 'add')) return;
    await reflectLearnedFile(target, matching[0]);
  } else {
    if (entry.connection) return;
    let state = await cloudState(target, entry.indexId, entry.operationId);
    assertScope(target, key);
    if (close && (state === 'CLEANUP_PENDING' || state === 'RETRYABLE')) {
      state = await closeCloudOperation(target, entry.indexId, entry.operationId);
    }
    if (state !== 'CLOSED' && state !== 'SUCCEEDED') return;
  }
  await changeState(key, (state) => {
    assertScope(target, key);
    state.detached = state.detached.filter((item) => item.operationId !== entry.operationId);
  });
}

async function listAllFolders(): Promise<TrainingDataApiItem[]> {
  const rows = await fetchAllPages(async (page, size) => {
    const res = await apiClient.get<PagedResponse<IndexRow>>(API_PATHS.INDEXES.LIST, {
      params: { page, size },
    });
    const content = res?.content ?? [];
    return { items: content, total: totalElementsOf(res, content.length) };
  }, FOLDER_PAGE_SIZE);
  return rows.map(indexRowToApiItem);
}

/** 対象に紐づく学習ファイルを、クラウドとローカルの学習先から集める */
async function findFiles(target: AdditionalLearningTarget, indexId?: string): Promise<LearningFiles> {
  const folders = new Map<string, TrainingDataApiItem>();
  const connections = new Map<string, LocalLearningConnection>();
  const localFiles = async (folder: TrainingDataApiItem) => {
    const connection = await learningConnection(folder);
    const files = await listFeedbackLearningFiles(folder, target, connection);
    connections.set(folder.id, connection);
    return files;
  };
  const cloudFiles = () =>
    apiClient.get<FeedbackLearningFile[]>(PATHS.LIST, { params: { ...target } });
  if (indexId) {
    const folder = await fetchTrainingFolder(indexId);
    folders.set(indexId, folder);
    const files =
      folder.type === 'LOCAL'
        ? await localFiles(folder)
        : (await cloudFiles()).filter((file) => file.indexId === indexId);
    return { folders, connections, files };
  }
  for (const folder of await listAllFolders()) folders.set(folder.id, folder);
  const localFolders = [...folders.values()].filter((folder) => folder.type === 'LOCAL');
  const [cloud, ...local] = await Promise.all([cloudFiles(), ...localFolders.map(localFiles)]);
  return { folders, connections, files: [...cloud, ...local.flat()] };
}

async function removeOldFiles(
  target: AdditionalLearningTarget,
  key: string,
  operation: PendingOperation,
  lookupIndexId: string | undefined,
  confirmedFiles: readonly LearningFileKey[] | null,
): Promise<void> {
  if (!operation.remaining.length && operation.phase !== 'confirm-delete') return;
  if (operation.phase === 'confirm-delete' && !confirmedFiles) {
    targetsChanged('削除する学習データを確認してください');
  }
  const failures: unknown[] = [];
  const queue = operation.phase === 'confirm-delete' ? (confirmedFiles ?? []) : operation.remaining;

  // 旧操作の削除済み分を再確認してから、残りの削除候補を比較する
  for (const old of queue) {
    let current = await findFiles(target, lookupIndexId);
    assertPending(target, key, operation);
    if (await resolveMissingDeletes(target, key, operation, current)) {
      current = await findFiles(target, lookupIndexId);
      assertPending(target, key, operation);
    }
    if (operation.added && !addedFile(operation, current)) {
      await savePending(target, key, operation, null);
      targetsChanged('追加先の学習データが見つからないため旧データを保持します');
    }
    if (operation.added && sameFile(old, operation.added)) {
      targetsChanged('追加した学習データが削除候補に含まれています');
    }
    const currentOld = fileKeys(current).filter(
      (file) => !operation.added || !sameFile(file, operation.added),
    );
    if (operation.phase === 'confirm-delete') {
      if (!confirmedFiles || !sameFileSet(currentOld, confirmedFiles)) {
        targetsChanged('確認した学習データが変わりました');
      }
      const differentConnection = operation.sentDeletes?.some(
        (sent) =>
          currentOld.some((file) => sameFile(file, sent)) &&
          !sameFileSet(
            currentOld.filter((file) => sameFile(file, sent)),
            [sent],
          ),
      );
      if (differentConnection) throw new Error('削除操作の元の接続先を確認できません');
      operation.remaining = currentOld;
      operation.phase = 'delete';
    }
    if (!sameFileSet(currentOld, operation.remaining)) {
      if (operation.added || operation.sentDeletes?.length) {
        operation.phase = 'confirm-delete';
        await savePending(target, key, operation, operation);
      } else {
        await savePending(target, key, operation, null);
      }
      targetsChanged('確認した学習データが変わりました');
    }
    const remaining = operation.remaining.find((file) => sameFile(file, old));
    if (!remaining) continue;

    try {
      const folder = current.folders.get(old.indexId);
      if (!folder) throw new Error('削除対象の学習先を確認できません');
      if (folder.type === 'LOCAL' && !remaining.connection) {
        throw new Error('削除操作の元の接続先を確認できません');
      }
      if (remaining.connection && folder.type !== 'LOCAL') {
        throw new Error('削除操作の接続先が変わりました');
      }
      if (!operation.sentDeletes?.some((file) => sameFile(file, old))) {
        operation.sentDeletes = [...(operation.sentDeletes ?? []), remaining];
        await savePending(target, key, operation, operation);
      }
      assertPending(target, key, operation);
      if (folder.type === 'LOCAL') {
        await deleteFeedbackLearningFile(folder, old.id, target, remaining.connection);
      } else {
        await apiClient.delete(PATHS.FILE(old.indexId, old.id), { params: { ...target } });
      }
      await finishDelete(target, key, operation, old);
    } catch (error) {
      assertPending(target, key, operation);
      failures.push(error);
    }
  }
  if (failures.length) throw new LearningErrors(failures, '学習データの削除が未完了です');
}

/** 削除を送ったのに一覧から消えている旧データを、削除済みとして片付ける */
async function resolveMissingDeletes(
  target: AdditionalLearningTarget,
  key: string,
  operation: PendingOperation,
  current: LearningFiles,
): Promise<boolean> {
  let refreshed = false;
  for (const old of operation.sentDeletes ?? []) {
    if (current.files.some((file) => sameFile(file, old))) continue;
    const folder = current.folders.get(old.indexId);
    if (old.connection && folder?.type === 'LOCAL') {
      await reflectDeletedLearningFile(folder, old.id, target, old.connection);
    } else if (!folder || old.connection || folder.type === 'LOCAL') {
      throw new Error('削除操作の元の接続先を確認できません');
    }
    await finishDelete(target, key, operation, old);
    refreshed = true;
  }
  return refreshed;
}

async function finishDelete(
  target: AdditionalLearningTarget,
  key: string,
  operation: PendingOperation,
  old: LearningFileKey,
): Promise<void> {
  operation.sentDeletes = operation.sentDeletes?.filter((file) => !sameFile(file, old));
  operation.remaining = operation.remaining.filter((file) => !sameFile(file, old));
  await savePending(target, key, operation, operation);
}

function fileKeys({ files, connections }: LearningFiles): LearningFileKey[] {
  return files.map(({ id, indexId }) => ({ id, indexId, connection: connections.get(indexId) }));
}

function destinationMatches(operation: PendingOperation, current: LearningFiles): boolean {
  const destination = operation.destinationIndexId;
  if (!destination) return false;
  const connection = current.connections.get(destination);
  if (operation.destinationConnection) {
    return isSameLocalLearningConnection(operation.destinationConnection, connection, 'add');
  }
  return !connection && current.folders.has(destination);
}

function addedFile(
  operation: PendingOperation,
  current: LearningFiles,
): FeedbackLearningFile | undefined {
  if (!destinationMatches(operation, current)) return undefined;
  const isLocal = !!operation.destinationConnection;
  const candidates = current.files.filter((file) => matchesAddition(file, operation, isLocal));
  if (candidates.length === 1 && (!operation.added || sameFile(candidates[0], operation.added))) {
    return candidates[0];
  }
  return undefined;
}

/** この操作で追加した学習ファイルか。クラウドは学習ファイル ID が操作 ID になる */
function matchesAddition(
  file: FeedbackLearningFile,
  operation: PendingOperation,
  isLocal: boolean,
): boolean {
  return (
    !!file.id &&
    file.indexId === operation.destinationIndexId &&
    file.status === 'ENABLE' &&
    (isLocal ? file.operationId === operation.operationId : file.id === operation.operationId)
  );
}

async function cloudState(
  target: AdditionalLearningTarget,
  indexId: string,
  operationId: string,
): Promise<CloudOperationState> {
  const { state } = await apiClient.get<{ state: CloudOperationState }>(
    API_PATHS.INDEXES.ADDITIONAL_LEARNING_OPERATION(indexId, operationId),
    { params: { ...target }, skipGlobalErrorToast: true },
  );
  return state;
}

async function closeCloudOperation(
  target: AdditionalLearningTarget,
  indexId: string,
  operationId: string,
): Promise<CloudOperationState> {
  const { state } = await apiClient.post<{ state: CloudOperationState }>(
    API_PATHS.INDEXES.ADDITIONAL_LEARNING_OPERATION_CLOSE(indexId, operationId),
    null,
    { params: { ...target }, skipGlobalErrorToast: true },
  );
  return state;
}

/** 操作を残すキー。テナント・ユーザー・対象ごとに分ける（別のログインの操作を続けない） */
function operationKey(target: AdditionalLearningTarget): string {
  const kind = 'feedbackId' in target ? 'feedback' : 'room';
  const id = 'feedbackId' in target ? target.feedbackId : target.roomId;
  return JSON.stringify([
    STORAGE_PREFIX,
    resolveTenantId(),
    useAuthStore.getState().user?.id,
    kind,
    id,
  ]);
}

function assertScope(target: AdditionalLearningTarget, key: string): void {
  if (key !== operationKey(target)) throw new Error('操作中にログイン情報が変わりました');
}

function assertPending(
  target: AdditionalLearningTarget,
  key: string,
  operation: PendingOperation,
): void {
  assertScope(target, key);
  if (read(key).pending?.operationId !== operation.operationId) {
    throw new LearningOperationEndedError('前の追加操作を終了しました');
  }
}

function read(key: string): OperationState {
  let saved: string | null;
  try {
    saved = localStorage.getItem(key);
  } catch {
    // 保存先を使えないブラウザーでは途中の操作は無い扱いにする（操作の開始は changeState で断る）
    return { pending: null, detached: [] };
  }
  if (!saved) return { pending: null, detached: [] };
  try {
    const record = JSON.parse(saved) as OperationState | PendingOperation;
    return 'detached' in record ? record : { pending: record, detached: [] };
  } catch {
    // 読めない記録で学習先ダイアログが開けなくならないよう、記録を消して途中の操作なしとする
    console.error('学習先の途中の操作を読めないため破棄します', key);
    localStorage.removeItem(key);
    return { pending: null, detached: [] };
  }
}

async function changeState<T>(key: string, change: (state: OperationState) => T): Promise<T> {
  // 排他できないブラウザーでは、二重に登録しないよう操作を始めない
  if (!navigator.locks) {
    notify('LEARNING_FOLDER_CHECK_FAILED');
    throw new Error('ブラウザーで学習先の操作を安全に開始できません');
  }
  return navigator.locks.request(key, () => {
    const state = read(key);
    const result = change(state);
    if (state.pending || state.detached.length) localStorage.setItem(key, JSON.stringify(state));
    else localStorage.removeItem(key);
    bumpRevision();
    return result;
  });
}

function savePending(
  target: AdditionalLearningTarget,
  key: string,
  operation: PendingOperation,
  pending: PendingOperation | null,
): Promise<void> {
  return changeState(key, (state) => {
    assertScope(target, key);
    if (state.pending?.operationId !== operation.operationId) {
      throw new LearningOperationEndedError('前の追加操作を終了しました');
    }
    state.pending = pending;
  });
}

function targetsChanged(message: string): never {
  notify('LEARNING_DATA_CHANGED');
  throw new LearningTargetsChangedError(message);
}

function notify(message: string): void {
  useToastStore.getState().error(i18n.t(`FEEDBACK.${message}`));
}

function cloudCleanupDestination(operation: PendingOperation | null): string | null {
  return operation?.phase === 'verify-add' &&
    operation.cleanupPending &&
    !operation.destinationConnection
    ? operation.destinationIndexId
    : null;
}

function canDetach(
  operation: PendingOperation | null,
): operation is PendingOperation & { destinationIndexId: string } {
  return (
    !!operation?.destinationIndexId && operation.phase === 'verify-add' && !operation.cleanupPending
  );
}

function canChooseAgain(operation: PendingOperation | null): boolean {
  return (
    canDetach(operation) ||
    (operation?.phase === 'confirm-delete' && !operation.sentDeletes?.length)
  );
}

function sameFileSet(left: readonly LearningFileKey[], right: readonly LearningFileKey[]): boolean {
  return (
    left.length === right.length &&
    right.every(
      (other) =>
        left.filter(
          (file) =>
            sameFile(file, other) &&
            (!other.connection ||
              isSameLocalLearningConnection(file.connection, other.connection, 'delete')),
        ).length === 1,
    )
  );
}

function isActiveLearningFile(file: FeedbackLearningFile): boolean {
  return file.status === undefined || file.status === 'ENABLE';
}

function sameFile(left: LearningFileKey, right: LearningFileKey): boolean {
  return left.id === right.id && left.indexId === right.indexId;
}

function isRejectedBeforeAddition(error: unknown, isPendingOperation: boolean): boolean {
  if (error instanceof LocalLearningResultUnknownError) return false;
  if (!(error instanceof ApiError)) return !isPendingOperation;
  // status 0 は通信自体の失敗（届いたか分からない）
  return !isPendingOperation && REJECTED_BEFORE_ADDITION_STATUSES.includes(error.status);
}

function isCleanupPendingResponse(error: unknown): boolean {
  if (!(error instanceof ApiError) || error.status !== HTTP_SERVICE_UNAVAILABLE) return false;
  const body = error.body;
  return (
    typeof body === 'object' &&
    body !== null &&
    'message' in body &&
    (body as { message: unknown }).message === CLEANUP_PENDING_MESSAGE
  );
}
