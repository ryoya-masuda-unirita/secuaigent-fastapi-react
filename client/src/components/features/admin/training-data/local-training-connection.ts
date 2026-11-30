import { apiClient, type ApiRequestOptions } from '@/lib/api-client';
import { API_PATHS } from '@/lib/constants/api-paths';
import type { LocalLearningConnection, LocalServerEndpoint, TrainingDataApiItem } from '@/types/training-data.types';
import { buildLocalServerUrl } from './local-training-api-helper';

/** ローカル用サーバーの API キーを送るヘッダー */
const LOCAL_SERVER_AUTH_HEADER = 'X-Server-Auth-Key';

/** 接続先の URL と、ローカル用サーバーへ付ける認証ヘッダー */
export interface LocalServerTarget {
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
export async function resolveLocalServer(folder: TrainingDataApiItem): Promise<LocalServerTarget> {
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
