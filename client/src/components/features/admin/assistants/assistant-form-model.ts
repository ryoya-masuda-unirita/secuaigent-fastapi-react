import type { AssistantOptions } from '@/hooks/use-assistant-list';
import type { FieldErrors } from '@/lib/utils/form-errors';
import type { AssistantApiItem, AssistantMutationPayload } from '@/types/admin/assistant.types';
import { ASSISTANT_SERVER_TYPE, NONE_OPTION_VALUE } from './assistant-list.constants';

/** 移植元 assistant-tab.component の `addForm`・`editForm` の Validators */
const NAME_MAX_LENGTH = 32;
const DESCRIPTION_MAX_LENGTH = 1000;

export interface AssistantFormValues {
  name: string;
  description: string;
  serverType: string;
  serverApi: string;
  categories: string[];
  model: string;
  includeHistory: boolean;
  iconColor: string;
  groups: string[];
  folder: string;
}

export type FieldName = keyof AssistantFormValues;

/** 画面に並ぶ順（誤りのある最初の項目へスクロールするため） */
export const FIELD_ORDER: FieldName[] = [
  'name',
  'serverType',
  'serverApi',
  'model',
  'folder',
  'categories',
  'groups',
  'description',
  'includeHistory',
];

export const EMPTY_VALUES: AssistantFormValues = {
  name: '',
  description: '',
  serverType: '',
  serverApi: '',
  categories: [],
  model: '',
  includeHistory: false,
  iconColor: '',
  groups: [],
  folder: '',
};

export type Touched = Partial<Record<FieldName, boolean>>;

/** Angular の Validators.required・maxLength と同じ判定（required は空文字だけを弾く） */
function validateField(value: string, maxLength: number | null, required: boolean): FieldErrors | null {
  if (required && value.length === 0) return { required: true };
  if (maxLength !== null && value.length > maxLength) {
    return { maxlength: { requiredLength: maxLength, actualLength: value.length } };
  }
  return null;
}

export function validate(values: AssistantFormValues): Partial<Record<FieldName, FieldErrors | null>> {
  return {
    name: validateField(values.name, NAME_MAX_LENGTH, true),
    description: validateField(values.description, DESCRIPTION_MAX_LENGTH, false),
    serverType: validateField(values.serverType, null, true),
    serverApi: validateField(values.serverApi, null, true),
    model: validateField(values.model, null, true),
  };
}

/** 移植元 `checkFolderWithServerCloud`。学習先指定のクラウドでは学習先フォルダが必須 */
export function isFolderRequired(values: AssistantFormValues): boolean {
  return (
    values.serverType === ASSISTANT_SERVER_TYPE.SAAS_RAG && values.folder.trim() === ''
  );
}

/** 移植元 `mapFormToApi` */
export function toPayload(values: AssistantFormValues): AssistantMutationPayload {
  const isRag = values.serverType === ASSISTANT_SERVER_TYPE.SAAS_RAG;
  return {
    type: values.serverType,
    name: values.name,
    description: values.description,
    includeHistory: values.includeHistory,
    iconColor: values.iconColor,
    groups: values.groups.filter((groupId) => groupId !== NONE_OPTION_VALUE),
    categoryIds: values.categories.filter((categoryId) => categoryId !== NONE_OPTION_VALUE),
    indexId: isRag ? values.folder || null : '',
    endpoints: [{ id: values.serverApi, model: values.model, url: '' }],
  };
}

/** 移植元 `getEditableEndpoint`。編集で見せる接続先を決める */
function getEditableEndpoint(assistant: AssistantApiItem): AssistantApiItem['endpoints'][number] | undefined {
  if (assistant.type === ASSISTANT_SERVER_TYPE.SECURE) {
    return (
      assistant.endpoints.find((endpoint) => endpoint.type === 'LOCAL_SERVER') ??
      assistant.endpoints[0]
    );
  }
  return (
    assistant.endpoints.find((endpoint) => String(endpoint.type).includes('CHAT')) ??
    assistant.endpoints[0]
  );
}

/** 移植元 `onEditAssistant` のフォームの初期値 */
export function toEditValues(assistant: AssistantApiItem, options: AssistantOptions): AssistantFormValues {
  const endpoint = getEditableEndpoint(assistant);
  const isAvailable =
    !!endpoint?.id &&
    options.serverApiOptions[assistant.type]?.some((option) => option.value === endpoint.id) === true;
  const serverApi = isAvailable ? (endpoint?.id ?? '') : '';
  const categoryIds =
    assistant.categories?.map((category) => category.id) ??
    (assistant.category?.id ? [assistant.category.id] : []);
  return {
    name: assistant.name,
    description: assistant.description ?? '',
    serverType: assistant.type,
    serverApi,
    categories: categoryIds,
    model: serverApi ? endpoint?.model || '' : '',
    includeHistory: assistant.includeHistory,
    iconColor: assistant.iconColor ?? '',
    groups: assistant.groups ?? [],
    folder: assistant.type === ASSISTANT_SERVER_TYPE.SAAS_RAG ? (assistant.indexId ?? '') : '',
  };
}

