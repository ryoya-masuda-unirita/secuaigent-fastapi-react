import { learningConnection, listFeedbackLearningFiles } from '@/components/features/admin/training-data/local-training-api';
import { indexRowToApiItem, type IndexRow } from '@/components/features/admin/training-data/training-data-api-normalize';
import { fetchTrainingFolder } from '@/hooks/use-training-data-detail';
import { apiClient } from '@/lib/api-client';
import { API_PATHS } from '@/lib/constants/api-paths';
import { fetchAllPages, totalElementsOf } from '@/lib/utils/fetch-all-pages';
import type { PagedResponse } from '@/types/api-response.type';
import type { AdditionalLearningTarget, FeedbackLearningFile, LocalLearningConnection, TrainingDataApiItem } from '@/types/training-data.types';
import type { LearningFiles } from './feedback-learning-types';

const FOLDER_PAGE_SIZE = 100;
const PATHS = API_PATHS.ADMIN.FEEDBACK_LEARNING_FILES;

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
export async function findFiles(target: AdditionalLearningTarget, indexId?: string): Promise<LearningFiles> {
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
