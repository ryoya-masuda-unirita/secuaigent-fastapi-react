import { useMutation } from '@tanstack/react-query';
import i18n from 'i18next';
import { useToastStore } from '@/components/shared/toast-store';
import { apiClient } from '@/lib/api-client';
import { isSavableLibraryTitle, LOCAL_LIBRARY_TITLE_MARKER } from '@/lib/chat/library-title';
import { updateLocalLibraryTitle } from '@/lib/chat/local-library-title-api';
import { API_PATHS } from '@/lib/constants/api-paths';
import type { LibraryUpdateRequest, LibraryUpdateResponse } from '@/types/chat/library-api.type';
import type { ViewerListItem } from '@/types/chat/viewer.type';

/** 保存しなかったことを示す。トーストは送る前に出しているので、呼び出し側には null だけを返す */
class UnsavableLibraryTitleError extends Error {}

/**
 * ビューワーの「ライブラリに保存」（移植元 `LibraryService.updateLibraryMetadata`・`updateLibraryMetadataWithLocalTitle`）。
 * 失敗の共通エラートーストは api-client が出す。
 * `mutateAsync` は失敗時に例外を投げるので、移植元と同じ「失敗なら null」は `saveLibraryMetadata` で返す。
 */
export function useLibraryMetadataSave() {
  const mutation = useMutation({
    mutationFn: async ({
      library,
      body,
    }: {
      library: ViewerListItem;
      body: LibraryUpdateRequest;
    }): Promise<LibraryUpdateResponse> => {
      if (!library.titleStoredLocally) {
        return apiClient.put<LibraryUpdateResponse>(API_PATHS.LIBRARIES.UPDATE(library.id), body);
      }
      // タイトルがローカルにあるライブラリは NAW に目印を送るため、NAW の名前の検証が効かない。送る前に同じ基準で弾く
      if (!isSavableLibraryTitle(body.name)) {
        // NAW が 400 を返したときと同じ、共通のエラー表示にする
        useToastStore.getState().error(i18n.t('COMMON.MESSAGES.ERROR.GENERAL'));
        throw new UnsavableLibraryTitleError();
      }
      // NAW で権限の確認と共有・タグの更新をしてから、ローカルにタイトルを保存する
      const response = await apiClient.put<LibraryUpdateResponse>(
        API_PATHS.LIBRARIES.UPDATE(library.id),
        { ...body, name: LOCAL_LIBRARY_TITLE_MARKER },
      );
      await updateLocalLibraryTitle(library.assistant, library.id, body.name, {
        skipGlobalErrorToast: false,
      });
      return response;
    },
  });

  const saveLibraryMetadata = async (
    library: ViewerListItem,
    body: LibraryUpdateRequest,
  ): Promise<{ id: string } | null> => {
    try {
      const response = await mutation.mutateAsync({ library, body });
      return response.data;
    } catch {
      // トーストは api-client（または送る前の検証）が出している。呼び出し側は null で失敗を知る
      return null;
    }
  };

  return { saveLibraryMetadata, isSaving: mutation.isPending };
}
