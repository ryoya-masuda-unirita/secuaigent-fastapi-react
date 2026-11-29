import { useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/shared/button';
import { Dialog } from '@/components/shared/dialog';
import { SvgIcon } from '@/components/shared/icons/svg-icon';
import { SelectWithSearch } from '@/components/shared/select-with-search';
import type { SelectOption } from '@/components/shared/types';
import { useLearningFolders } from '@/hooks/use-feedback';
import type { AdditionalLearningTarget } from '@/types/training-data.types';
import type { AddLearning } from './feedback-learning-operation';
import { isCloudAllowed } from './feedback-learning-source';
import { useFeedbackLearningDialog, type FolderCandidates } from './use-feedback-learning-dialog';

/** ダイアログの幅（移植元 `width: '800px', maxWidth: '90vw'`） */
const DIALOG_WIDTH = 'min(800px, 90vw)';

interface FolderModalProps {
  /** 開いた行の学習先フォルダ ID（なければ未選択） */
  initialFolderId: string | null;
  /** 学習の対象（回答精度は評価、満足度はルーム） */
  target: AdditionalLearningTarget;
  /** 学習先へ追加学習を送る */
  add: AddLearning;
  /** 操作のあとに一覧を読み直す */
  onReload: () => void;
  onClose: () => void;
  /** 学習する回答がすべて通常の回答と確かめる。確かめられなければ例外を投げる */
  checkCloudSource: () => Promise<unknown>;
}

/**
 * 移植元 `FolderModalComponent` を入れた `DialogComponent`（`FeedbackLearningDialogController` が開く）。
 * 学習先フォルダを選んで追加・変更・解除する。親は開いている間だけ描画する（開くたびに状態を作り直す）。
 */
export function FolderModal({
  initialFolderId,
  target,
  add,
  onReload,
  onClose,
  checkCloudSource,
}: FolderModalProps) {
  const { t } = useTranslation();
  const foldersQuery = useLearningFolders();
  const folders = useMemo(() => foldersQuery.data ?? [], [foldersQuery.data]);
  const hasCloudFolder = folders.some((folder) => folder.type !== 'LOCAL');
  const sourceKey = 'feedbackId' in target ? target.feedbackId : target.roomId;

  // 権限のある一覧にクラウドが無ければ、クラウド可否を調べる本文の照会をしない（NAW-1462 BF-01）
  const cloudQuery = useQuery({
    queryKey: ['feedback', 'cloud-source', sourceKey],
    enabled: hasCloudFolder,
    gcTime: 0,
    // 失敗は「確認できない」と表示する。再試行で表示を遅らせない（開き直せば調べ直す）
    retry: false,
    queryFn: () => isCloudAllowed(checkCloudSource),
  });

  // セキュア・出所不明の回答は、ローカルだけを候補にする（確認が終わるまでもローカルだけ）
  const candidates = useMemo<FolderCandidates>(() => {
    if (!foldersQuery.data) {
      return { ids: [], state: foldersQuery.isError ? 'failed' : 'loading' };
    }
    const allowCloud = hasCloudFolder && cloudQuery.data === true;
    return {
      ids: folders
        .filter((folder) => folder.type === 'LOCAL' || allowCloud)
        .map((folder) => folder.id),
      // 照会の通信失敗は、正常に調べてクラウド不可だった場合と区別して案内する（移植元 `observeFolderCandidates`）
      state: !hasCloudFolder
        ? 'ready'
        : cloudQuery.isError
          ? 'failed'
          : cloudQuery.isLoading
            ? 'loading'
            : 'ready',
    };
  }, [
    foldersQuery.data,
    foldersQuery.isError,
    folders,
    hasCloudFolder,
    cloudQuery.data,
    cloudQuery.isError,
    cloudQuery.isLoading,
  ]);

  const dialog = useFeedbackLearningDialog({
    savedIndexId: initialFolderId,
    target,
    add,
    reload: onReload,
    close: onClose,
    candidates,
  });

  // 選び直せない学習先は、保存した操作の状態を描画ごとに読んで決める
  const folderOptions: SelectOption[] = folders
        .filter((folder) => dialog.allowedFolders.includes(folder.id))
        .map((folder) => ({
          value: folder.id,
          label: folder.name,
          category: folder.category,
          ...(dialog.isBlocked(folder.id)
            ? { disabled: true, description: t('FEEDBACK.LEARNING_BLOCKED_DESTINATION') }
            : { description: folder.description }),
        }));

  // 保存済みの学習先が候補から外れたときは、名前と「学習を解除」だけを出す（選択肢には出さない）。
  // 候補を確かめられなかったとき（照会の通信失敗）も出さない。一時的な失敗で有効な学習を解除させない
  const excludedSelectedFolder =
    dialog.candidatesChecked &&
    dialog.selectedFolder &&
    dialog.selectedFolder === initialFolderId &&
    !dialog.allowedFolders.includes(dialog.selectedFolder)
      ? folders.find((folder) => folder.id === dialog.selectedFolder)
      : undefined;

  const uncertainFolderName = dialog.uncertainOperation
    ? (folders.find((folder) => folder.id === dialog.uncertainOperation?.indexId)?.name ?? null)
    : null;

  return (
    <Dialog
      open
      title={t('FEEDBACK.SPECIFY_FOLDER')}
      cancelText={t('COMMON.CANCEL')}
      confirmText={dialog.confirmText}
      showCancel
      showConfirm
      buttonAlign="right"
      dialogWidth={DIALOG_WIDTH}
      confirmDanger={dialog.confirmDanger}
      confirmDisabled={dialog.confirmDisabled}
      confirmLoading={dialog.confirmLoading}
      confirmTestid="feedback-learning-confirm-button"
      cancelTestid="feedback-learning-cancel-button"
      onConfirm={dialog.confirm}
      onClose={onClose}
    >
      <div className="flex flex-col gap-4 md:gap-6">
        <div className="flex flex-col gap-2 p-4 rounded-xl bg-bg-secondary md:gap-2 md:p-6">
          <div className="flex gap-1 items-start md:gap-2">
            <span className="shrink-0" aria-hidden="true">
              <SvgIcon name="lightbulb" className="w-5 h-5 text-brand-primary" />
            </span>
            <p className="flex-1 min-w-0 text-label-large md:text-label-x-large">
              {t('FEEDBACK.ACCURACY_DESCRIPTION')}
            </p>
          </div>
          {dialog.uncertainOperation && (
            <p
              className="text-body-small"
              role="status"
              data-testid="feedback-learning-uncertain-status"
            >
              {uncertainFolderName
                ? t('FEEDBACK.LEARNING_UNKNOWN_DESTINATION', { folderName: uncertainFolderName })
                : t('FEEDBACK.LEARNING_UNKNOWN_DESTINATION_FALLBACK')}
            </p>
          )}
          {dialog.chooseAgainOperationId ? (
            <Button
              className="self-start"
              variant="outline"
              disabled={dialog.isBusy}
              dataTestid="feedback-learning-detach-button"
              onClick={() => dialog.detach(dialog.chooseAgainOperationId!)}
            >
              {t(
                dialog.uncertainOperation
                  ? 'FEEDBACK.LEARNING_DETACH_OPERATION'
                  : 'FEEDBACK.LEARNING_LEAVE_RECONFIRMATION',
              )}
            </Button>
          ) : (
            dialog.hasDetached &&
            !dialog.uncertainOperation && (
              <Button
                className="self-start"
                variant="outline"
                disabled={dialog.isBusy || dialog.isReviewing}
                dataTestid="feedback-learning-reconcile-button"
                onClick={dialog.reviewDetached}
              >
                {t('FEEDBACK.LEARNING_RECONCILE_DETACHED')}
              </Button>
            )
          )}
          {dialog.statusMessage && (
            <p className="text-body-small" role="status">
              {dialog.statusMessage}
            </p>
          )}
          {dialog.removalSummary && (
            <p
              className="text-body-small whitespace-pre-line"
              role="status"
              data-testid="feedback-learning-summary"
            >
              {dialog.removalSummary}
            </p>
          )}
        </div>

        <div className="flex flex-col gap-1">
          <span className="text-label text-text-strong">
            {t('FEEDBACK.FOLDER_MODAL_FOLDER_LABEL')}
          </span>
          {excludedSelectedFolder && (
            <>
              <span>{excludedSelectedFolder.name}</span>
              <Button
                variant="outline"
                disabled={dialog.isSelectionDisabled}
                dataTestid="feedback-learning-folder-clear-saved-button"
                onClick={() => dialog.setSelectedFolder(null)}
              >
                {t('FEEDBACK.REMOVE_LEARNING')}
              </Button>
            </>
          )}
          <SelectWithSearch
            className="w-full"
            options={folderOptions}
            value={dialog.selectedFolder}
            disabled={dialog.candidatesLoading || dialog.isSelectionDisabled}
            placeholder={t('FEEDBACK.FOLDER_MODAL_FOLDER_PLACEHOLDER')}
            supportText={t('FEEDBACK.FOLDER_MODAL_FOLDER_SUPPORT')}
            testidPrefix="feedback-learning-folder"
            onValueChange={dialog.setSelectedFolder}
          />
        </div>
      </div>
    </Dialog>
  );
}
