import { useQuery } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Dialog } from '@/components/shared/dialog';
import { SvgIcon } from '@/components/shared/icons/svg-icon';
import { SelectWithSearch } from '@/components/shared/select-with-search';
import type { SelectOption } from '@/components/shared/types';
import { useLearningFolders } from '@/hooks/use-feedback';
import { isCloudAllowed } from './feedback-learning-source';

/** ダイアログの幅（移植元 `width: '800px', maxWidth: '90vw'`） */
const DIALOG_WIDTH = 'min(800px, 90vw)';

interface FolderModalProps {
  /** 開いた行の学習先フォルダ ID（なければ未選択） */
  initialFolderId: string | null;
  /** 追加学習の登録中か（確認ボタンのスピナー） */
  isAdding: boolean;
  /** 「追加学習」を押したとき。選んだフォルダ ID を渡す */
  onConfirm: (folderId: string) => void;
  onClose: () => void;
  /** 学習対象（評価・ルーム）の ID。クラウド可否の確認結果を対象ごとに持つ */
  sourceKey: string;
  /** 学習する回答がすべて通常の回答と確かめる。確かめられなければ例外を投げる */
  checkCloudSource: () => Promise<unknown>;
}

/**
 * 移植元 `FolderModalComponent` を入れた `DialogComponent`。学習先フォルダを選んで追加学習する。
 * 親は開いている間だけ描画する（開くたびに選択を行の値へ戻す移植元の挙動に相当）。
 */
export function FolderModal({
  initialFolderId,
  isAdding,
  onConfirm,
  onClose,
  sourceKey,
  checkCloudSource,
}: FolderModalProps) {
  const { t } = useTranslation();
  const foldersQuery = useLearningFolders();
  const [selectedFolder, setSelectedFolder] = useState<string | null>(initialFolderId);
  const folders = useMemo(() => foldersQuery.data ?? [], [foldersQuery.data]);
  const hasCloudFolder = folders.some((folder) => folder.type !== 'LOCAL');

  // 権限のある一覧にクラウドが無ければ、クラウド可否を調べる本文の照会をしない（NAW-1462 BF-01）
  const cloudQuery = useQuery({
    queryKey: ['feedback', 'cloud-source', sourceKey],
    enabled: hasCloudFolder,
    gcTime: 0,
    queryFn: () => isCloudAllowed(checkCloudSource),
  });
  const cloudAllowed = hasCloudFolder && cloudQuery.data === true;

  const folderOptions = useMemo<SelectOption[]>(
    () =>
      // セキュア・出所不明の回答は、ローカルだけを追加先に出す（確認が終わるまでもローカルだけ）
      folders
        .filter((folder) => cloudAllowed || folder.type === 'LOCAL')
        .map((folder) => ({
          value: folder.id,
          label: folder.name,
          description: folder.description,
          category: folder.category,
        })),
    [folders, cloudAllowed],
  );
  const canConfirm =
    selectedFolder !== null && folderOptions.some((option) => option.value === selectedFolder);

  return (
    <Dialog
      open
      title={t('FEEDBACK.SPECIFY_FOLDER')}
      cancelText={t('COMMON.CANCEL')}
      confirmText={t('FEEDBACK.ADD_LEARNING')}
      showCancel
      showConfirm
      buttonAlign="right"
      dialogWidth={DIALOG_WIDTH}
      confirmDisabled={!canConfirm}
      confirmLoading={isAdding}
      onConfirm={() => {
        if (selectedFolder && canConfirm) onConfirm(selectedFolder);
      }}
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
        </div>

        <div className="flex flex-col gap-1">
          <span className="text-label text-text-strong">
            {t('FEEDBACK.FOLDER_MODAL_FOLDER_LABEL')}
          </span>
          <SelectWithSearch
            className="w-full"
            options={folderOptions}
            value={selectedFolder}
            placeholder={t('FEEDBACK.FOLDER_MODAL_FOLDER_PLACEHOLDER')}
            supportText={t('FEEDBACK.FOLDER_MODAL_FOLDER_SUPPORT')}
            onValueChange={setSelectedFolder}
          />
        </div>
      </div>
    </Dialog>
  );
}
