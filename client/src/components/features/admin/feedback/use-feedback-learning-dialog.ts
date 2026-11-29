import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { useTranslation } from 'react-i18next';
import type { AdditionalLearningTarget } from '@/types/training-data.types';
import * as learningOperation from './feedback-learning-operation';
import {
  LearningTargetsChangedError,
  type AddLearning,
  type LearningFileKey,
  type LearningFileSummary,
} from './feedback-learning-operation';

// 移植元 feedback-list/components/folder-modal/feedback-learning-dialog.controller.ts（NAW-1419）
//
// 学習先ダイアログの状態。選んだ学習先と途中の操作から、確定ボタンの文言（追加・変更・解除・続ける）、
// 押せるか、削除する件数の案内、選び直しのボタンを決める。移植元の signal は state、computed は描画時の計算にした。

/** 学習先の候補（権限と、学習する回答の出所で絞ったもの） */
export interface FolderCandidates {
  ids: readonly string[];
  state: 'ready' | 'loading' | 'failed';
}

export interface UseFeedbackLearningDialogParams {
  /** 開いた行の学習先フォルダ ID（なければ未選択） */
  savedIndexId: string | null;
  target: AdditionalLearningTarget;
  add: AddLearning;
  /** 操作のあとに一覧を読み直す */
  reload: () => void;
  /** 操作が済んだらダイアログを閉じる */
  close: () => void;
  candidates: FolderCandidates;
}

/** 結果が分からない操作（学習先と操作 ID） */
export interface UncertainOperation {
  indexId: string;
  operationId: string;
}

export function useFeedbackLearningDialog({
  savedIndexId,
  target,
  add,
  reload,
  close,
  candidates,
}: UseFeedbackLearningDialogParams) {
  const { t } = useTranslation();
  // 別のタブ・自分の操作で状態が変わったら描き直す（移植元の `operationRevision`）
  useSyncExternalStore(
    learningOperation.subscribeLearningOperations,
    learningOperation.learningOperationRevision,
  );
  const [selectedFolder, setSelectedFolder] = useState<string | null>(() => {
    const pending = learningOperation.pendingDestination(target);
    return pending === undefined ? savedIndexId : pending;
  });
  const [files, setFiles] = useState<readonly LearningFileSummary[] | null>(null);
  const [inspection, setInspection] = useState<'loading' | 'ready' | 'failed'>('loading');
  const [processing, setProcessing] = useState(false);
  const [reviewing, setReviewing] = useState(false);
  const [recoveryMessage, setRecoveryMessage] = useState<string | null>(null);
  const requestIdRef = useRef(0);
  // 親は開いている間だけ描画するため、マウント中を「開いている」とみなす
  const openRef = useRef(true);
  useEffect(() => {
    openRef.current = true;
    return () => {
      openRef.current = false;
    };
  }, []);
  const isOpen = () => openRef.current;

  // 削除対象を調べる。結果は非同期に反映する（開いた直後の 1 回目は 'loading' から始まるため状態を変えない）
  const runInspection = useCallback(() => {
    const requestId = ++requestIdRef.current;
    learningOperation.describe(target).then(
      (described) => {
        if (requestId !== requestIdRef.current || !openRef.current) return;
        setFiles(described);
        setInspection('ready');
      },
      () => {
        if (requestId !== requestIdRef.current || !openRef.current) return;
        setInspection('failed');
      },
    );
  }, [target]);

  const inspect = useCallback(() => {
    setInspection('loading');
    runInspection();
  }, [runInspection]);

  const allowedFolders = candidates.ids;
  const candidateState = candidates.state;

  const pendingDestination = learningOperation.pendingDestination(target);
  const pendingOperationId = learningOperation.pendingOperationId(target) ?? null;
  const uncertainOperation: UncertainOperation | null =
    pendingDestination && pendingOperationId && learningOperation.resultUncertain(target)
      ? { indexId: pendingDestination, operationId: pendingOperationId }
      : null;
  const needsReconfirmation = learningOperation.requiresReconfirmation(target);
  const continuingMove =
    !!pendingDestination &&
    pendingDestination === selectedFolder &&
    learningOperation.isFinishingMove(target);
  // 後片付けが未完了の学習先が候補から外れたら、後片付けしてから選び直させる（NAW-1462）
  const excludedCleanupOperationId =
    pendingDestination &&
    candidateState === 'ready' &&
    !allowedFolders.includes(pendingDestination) &&
    learningOperation.cleanupPendingDestination(target) === pendingDestination
      ? pendingOperationId
      : null;

  const isBlocked = (indexId: string) => learningOperation.isBlockedDestination(target, indexId);

  const isRemoval =
    selectedFolder === null &&
    (savedIndexId !== null || !!files?.length || learningOperation.isPending(target, null));

  const isChange = (() => {
    if (!selectedFolder) return false;
    if (needsReconfirmation && selectedFolder === pendingDestination) return true;
    if (savedIndexId) return selectedFolder !== savedIndexId;
    return !!files?.length && !files.some((folder) => folder.indexId === selectedFolder);
  })();

  const confirmDisabled = (() => {
    if (processing) return true;
    const excluded = selectedFolder !== null && !allowedFolders.includes(selectedFolder);
    if (pendingDestination !== undefined) {
      if (uncertainOperation || excludedCleanupOperationId) return false;
      return (
        pendingDestination !== selectedFolder ||
        (needsReconfirmation && inspection !== 'ready') ||
        (excluded && !continuingMove)
      );
    }
    if (selectedFolder !== null && (excluded || isBlocked(selectedFolder))) return true;
    if ((savedIndexId !== null || isRemoval || isChange) && inspection !== 'ready') return true;
    if (selectedFolder !== null) {
      if (selectedFolder !== savedIndexId) return false;
      return !learningOperation.isPending(target, selectedFolder);
    }
    return !isRemoval && !learningOperation.isPending(target, null);
  })();

  const confirmText = (() => {
    if (excludedCleanupOperationId) return t('FEEDBACK.LEARNING_CLOSE_CLEANUP_AND_RESELECT');
    if (uncertainOperation || (!needsReconfirmation && continuingMove)) {
      return t('FEEDBACK.LEARNING_CONTINUE_OPERATION');
    }
    if (isRemoval) return t('FEEDBACK.REMOVE_LEARNING');
    if (isChange) return t('FEEDBACK.CHANGE_LEARNING_FOLDER');
    return t('FEEDBACK.ADD_LEARNING');
  })();

  const removalSummary = (() => {
    if (uncertainOperation || excludedCleanupOperationId || (!isRemoval && !isChange)) return null;
    if (!files) return null;
    if (!files.length) return t('FEEDBACK.LEARNING_NO_DATA_TO_REMOVE');
    return files
      .map(({ name, count }) =>
        t('FEEDBACK.LEARNING_REMOVE_CONFIRMATION', { folderName: name, count }),
      )
      .join('\n');
  })();

  const statusMessage = (() => {
    if (recoveryMessage) return t(recoveryMessage);
    if (candidateState === 'loading') return t('CHAT.LOADING');
    if (candidateState === 'failed' || inspection === 'failed') {
      return t('FEEDBACK.LEARNING_FOLDER_CHECK_FAILED');
    }
    if (inspection === 'loading' && (isRemoval || needsReconfirmation)) {
      return t('FEEDBACK.LEARNING_TARGET_LOADING');
    }
    if (needsReconfirmation) return t('FEEDBACK.LEARNING_RECONFIRM_REMOVAL');
    return null;
  })();

  const confirmDanger = !uncertainOperation && !excludedCleanupOperationId && isRemoval;
  const chooseAgainOperationId = learningOperation.canChooseAgainFor(target)
    ? pendingOperationId
    : null;
  const isSelectionDisabled =
    processing || !!uncertainOperation || !!excludedCleanupOperationId || needsReconfirmation;
  const detachedExists = learningOperation.hasDetached(target);

  const reviewDetached = useCallback(
    async (closeOperations: boolean) => {
      if (!openRef.current) return;
      setReviewing(true);
      setRecoveryMessage(null);
      try {
        await learningOperation.reconcileDetached(target, closeOperations);
      } catch {
        if (openRef.current) setRecoveryMessage('FEEDBACK.LEARNING_RECONCILIATION_FAILED');
      } finally {
        if (openRef.current) {
          setReviewing(false);
          inspect();
        }
        reload();
      }
    },
    [inspect, reload, target],
  );

  // 開いたときに削除対象を調べ、切り離した操作があれば結果を照会する（移植元 `open`）
  useEffect(() => {
    runInspection();
    // 照会中の表示は状態で持つため、effect の外（次のマイクロタスク）で始める
    if (learningOperation.hasDetached(target)) queueMicrotask(() => void reviewDetached(false));
    // 開いたときに 1 回だけ行う
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const confirmedFiles = (): LearningFileKey[] | null => {
    if (!isRemoval && !isChange) return null;
    return (files ?? []).flatMap(({ indexId, fileIds, connection }) =>
      fileIds.map((id) => ({
        id,
        indexId,
        ...(connection === undefined ? {} : { connection }),
      })),
    );
  };

  const confirm = async () => {
    if (!isOpen() || confirmDisabled) return;
    const cleanupId = excludedCleanupOperationId;
    const destination = uncertainOperation?.indexId ?? selectedFolder;
    const action = cleanupId
      ? () => learningOperation.closePendingCleanup(target, cleanupId)
      : () =>
          learningOperation.execute(
            target,
            destination,
            add,
            confirmedFiles(),
            pendingOperationId,
          );
    setProcessing(true);
    setRecoveryMessage(null);
    let completed = false;
    try {
      await action();
      completed = true;
    } catch (error) {
      // 失敗の案内は操作の側でトーストに出している。対象が変わったら削除対象を調べ直す
      if (isOpen()) {
        if (cleanupId) setRecoveryMessage('FEEDBACK.LEARNING_RECONCILIATION_FAILED');
        else if (error instanceof LearningTargetsChangedError) inspect();
      }
    } finally {
      if (isOpen()) setProcessing(false);
      reload();
    }
    if (completed && isOpen()) close();
  };

  const detachCurrent = async (expectedId: string) => {
    if (!isOpen() || processing) return;
    setProcessing(true);
    setRecoveryMessage(null);
    try {
      await learningOperation.detach(target, expectedId);
      if (!isOpen()) return;
      setSelectedFolder(savedIndexId);
      setFiles(null);
      inspect();
    } catch {
      if (isOpen()) setRecoveryMessage('FEEDBACK.LEARNING_DETACH_FAILED');
    } finally {
      if (isOpen()) setProcessing(false);
    }
  };

  return {
    selectedFolder,
    setSelectedFolder,
    allowedFolders,
    candidatesLoading: candidateState === 'loading',
    /** 候補を確かめ終えた（取得中・取得失敗でない）。候補外の判定はこのときだけ行う */
    candidatesChecked: candidateState === 'ready',
    confirmText,
    confirmDisabled,
    confirmDanger,
    confirmLoading: processing,
    removalSummary,
    statusMessage,
    uncertainOperation,
    chooseAgainOperationId,
    isSelectionDisabled,
    isBlocked,
    isBusy: processing,
    isReviewing: reviewing,
    hasDetached: detachedExists,
    confirm: () => void confirm(),
    detach: (expectedId: string) => void detachCurrent(expectedId),
    reviewDetached: () => {
      if (!processing) void reviewDetached(true);
    },
  };
}
