import type {
  Execution,
  GraphData,
  PropertyCatalog,
  Resolution,
  RunInput,
  RunResult,
  ServiceIdList,
  WorkflowSummary,
} from './types';

const BASE_PATH = '/admin/workflows';
const CATALOG_PATH = '/admin/property-catalog';
const SERVICE_IDS_PATH = '/admin/service-ids';
const EXECUTIONS_PATH = '/admin/executions';
const NO_CONTENT = 204;
/** 通信そのものに失敗したときの status。 */
export const NETWORK_ERROR_STATUS = 0;
export const CONNECTION_ERROR_MESSAGE = 'エミュレーターに接続できません';

/** 管理用 API の失敗。サーバーの理由（detail）か、通信の失敗を持つ。 */
export class ApiError extends Error {
  readonly status: number;
  readonly code?: string;

  constructor(status: number, message: string, code?: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

async function errorDetail(response: Response): Promise<{ message: string; code?: string }> {
  try {
    const body: unknown = await response.json();
    if (
      typeof body === 'object' &&
      body !== null &&
      'detail' in body &&
      typeof body.detail === 'string'
    ) {
      return { message: body.detail };
    }
    if (
      typeof body === 'object' &&
      body !== null &&
      'detail' in body &&
      typeof body.detail === 'object' &&
      body.detail !== null &&
      'message' in body.detail &&
      typeof body.detail.message === 'string'
    ) {
      const code = 'code' in body.detail && typeof body.detail.code === 'string'
        ? body.detail.code
        : undefined;
      return { message: body.detail.message, code };
    }
  } catch {
    // 本文が JSON でないときは、ステータスだけで伝える
  }
  return { message: `エミュレーターがエラーを返しました（HTTP ${response.status}）` };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new ApiError(NETWORK_ERROR_STATUS, CONNECTION_ERROR_MESSAGE);
  }
  if (!response.ok) {
    const detail = await errorDetail(response);
    throw new ApiError(response.status, detail.message, detail.code);
  }
  if (response.status === NO_CONTENT) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

function jsonInit(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  };
}

export function listWorkflows(): Promise<WorkflowSummary[]> {
  return request(BASE_PATH);
}

export function getWorkflow(id: string): Promise<GraphData> {
  return request(`${BASE_PATH}/${encodeURIComponent(id)}`);
}

/** 既存の定義を保存せずに、ポートを持つ形式へ変換する。 */
export function migrateWorkflow(graph: GraphData): Promise<GraphData> {
  return request(`${BASE_PATH}/migrate?target_version=5`, jsonInit('POST', graph));
}

export function createWorkflow(graph: GraphData): Promise<GraphData> {
  return request(BASE_PATH, jsonInit('POST', graph));
}

export function updateWorkflow(id: string, graph: GraphData): Promise<GraphData> {
  return request(`${BASE_PATH}/${encodeURIComponent(id)}`, jsonInit('PUT', graph));
}

export function deleteWorkflow(id: string): Promise<void> {
  return request(`${BASE_PATH}/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

export function validateWorkflow(graph: GraphData): Promise<{ ok: boolean }> {
  return request(`${BASE_PATH}/validate`, jsonInit('POST', graph));
}

export function getPropertyCatalog(): Promise<PropertyCatalog> {
  return request(CATALOG_PATH);
}

/** ファイルの中身を base64 にする（data URL の「,」より後ろ）。 */
export function fileToBase64(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const url = String(reader.result);
      resolve(url.slice(url.indexOf(',') + 1));
    };
    reader.onerror = () => reject(reader.error ?? new Error('ファイルを読めません'));
    reader.readAsDataURL(file);
  });
}

/** ファイルを、試し実行の本文の形（filename・contentType・base64 の data）にする。 */
async function fileBody(file: File): Promise<Record<string, unknown>> {
  return { filename: file.name, contentType: file.type || null, data: await fileToBase64(file) };
}

/** 試し実行の本文に、空でない文字列の項目だけを足す。 */
function putText(body: Record<string, unknown>, key: string, value: string | undefined) {
  const text = value?.trim();
  if (text) body[key] = text;
}

/**
 * 保存したワークフローを試し実行する。ファイルは base64 にして、JSON で送る。
 * ワークフローの種類に合わない項目は、画面が入れない（エミュレーターは、要るものだけを使う）。
 */
export async function runWorkflow(id: string, input: RunInput): Promise<RunResult> {
  const body: Record<string, unknown> = {};
  if (input.question !== undefined) body.question = input.question;
  if (input.attachment) body.attachment = await fileBody(input.attachment);
  // 本文が空の発言は送らない（server-local も、空の履歴は送らない）
  const history = (input.history ?? []).filter((turn) => turn.content.trim() !== '');
  if (history.length > 0) body.history = history;
  if (input.file) body.file = await fileBody(input.file);
  putText(body, 'splitLength', input.splitLength);
  putText(body, 'filepath', input.filepath);
  putText(body, 'start', input.start);
  putText(body, 'end', input.end);
  const partIds = (input.partIds ?? []).map((part) => part.trim()).filter(Boolean);
  if (partIds.length > 0) body.partIds = partIds;
  putText(body, 'suffix', input.suffix);
  return request(`${BASE_PATH}/${encodeURIComponent(id)}/run`, jsonInit('POST', body));
}

/** サービス ID で呼ばれたら、どのワークフロー・どのモデルで動くかを調べる。 */
export function resolveServiceId(serviceId: string): Promise<Resolution> {
  return request(`${SERVICE_IDS_PATH}/resolve?serviceId=${encodeURIComponent(serviceId)}`);
}

/** 登録のあるサービス ID の一覧（完全一致・末尾 *・受け皿 *）。 */
export function listServiceIds(): Promise<ServiceIdList> {
  return request(SERVICE_IDS_PATH);
}

/** server-local から呼ばれた最近の実行（新しい順）。 */
export async function listExecutions(): Promise<Execution[]> {
  const body = await request<{ executions: Execution[] }>(EXECUTIONS_PATH);
  return body.executions;
}
