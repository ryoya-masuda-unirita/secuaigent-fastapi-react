import i18next from 'i18next';
import { getLibraryStreamBridge } from '@/lib/chat/library-stream-bridge';
import type { ContentFetchFailure } from '@/lib/chat/message-contents-api';
import { useToastStore } from '@/components/shared/toast-store';
import type { MessageContentTextData } from '@/types/chat/message-api.type';
import type { Message } from '@/types/chat/message.type';

/** 本文取得の失敗理由のうち、ローカルサーバーの接続情報の不備にあたるもの */
const INVALID_ENDPOINT_REASONS = [
  'no_endpoint',
  'missing_destination',
  'missing_api_key',
  'assistant_not_found',
];

export function buildMessageContentFormData(options: {
  textData: MessageContentTextData;
  attachmentFiles?: File[];
}): FormData {
  const formData = new FormData();
  formData.append(
    'textData',
    new Blob([JSON.stringify(options.textData)], { type: 'application/json' }),
  );
  for (const file of options.attachmentFiles ?? []) {
    formData.append('attachmentFiles', file);
  }
  return formData;
}

/** ライブラリ生成を「いま進行中のストリーム」としてビューワーへ流す。開始・途中失敗・終了を 1 か所で扱う */
export function createLibraryStreamSession(roomId: string | null) {
  let token: number | null = null;
  const bridge = getLibraryStreamBridge();

  const ensureToken = (): number | null => {
    if (!bridge) return null;
    token ??= bridge.beginLibraryStream(roomId);
    return token;
  };

  return {
    handlers: {
      onLibraryTitleDelta: (text: string) => {
        const current = ensureToken();
        if (current !== null) bridge?.appendLibraryTitleDelta(current, text);
      },
      onLibraryContentDelta: (text: string) => {
        const current = ensureToken();
        if (current !== null) bridge?.appendLibraryContentDelta(current, text);
      },
    },
    /** 途中で失敗したとき。表示をサーバー上の内容へ復元する */
    abort: () => {
      if (token !== null) {
        void bridge?.abortLibraryStream(token);
        token = null;
      }
    },
    /** ストリームが終わったとき（abort 済みなら何もしない） */
    end: () => {
      if (token !== null) {
        void bridge?.endLibraryStream(token, roomId ?? undefined);
      }
    },
  };
}

export function notifyContentFetchFailures(failures: ContentFetchFailure[]): void {
  const toast = useToastStore.getState();
  const hasInvalidEndpoint = failures.some((failure) =>
    INVALID_ENDPOINT_REASONS.includes(failure.reason),
  );
  const hasFetchFailed = failures.some((failure) => failure.reason === 'fetch_failed');

  if (hasInvalidEndpoint) {
    toast.warning(i18next.t('CHAT.MESSAGES.LOCAL_ENDPOINT_INVALID'));
  }
  if (hasFetchFailed) {
    toast.warning(i18next.t('CHAT.MESSAGES.LOCAL_FETCH_FAILED'));
  }
  if (!hasInvalidEndpoint && !hasFetchFailed) {
    toast.warning(i18next.t('CHAT.MESSAGES.PARTIAL_LOAD_FAILED'));
  }
}

/** 楽観的に追加する「ユーザーの発言」と「回答待ちの assistant」を作る */
export function buildPendingTurn(params: {
  now: number;
  userMessage: Omit<Message, 'id' | 'messageId' | 'role' | 'status' | 'answer' | 'context' | 'referenceFilePaths' | 'isRated'>;
  assistantId?: string;
}): { userMessage: Message; pendingAssistant: Message } {
  const userId = `msg-${params.now}`;
  const userMessage: Message = {
    id: userId,
    messageId: userId,
    role: 'user',
    status: 'COMPLETE',
    answer: '',
    context: '',
    referenceFilePaths: [],
    isRated: false,
    ...params.userMessage,
  };
  const pendingAssistant: Message = {
    id: `msg-${params.now + 1}`,
    messageId: '',
    role: 'assistant',
    status: 'PENDING',
    question: '',
    answer: '',
    context: '',
    attachmentFiles: [],
    referenceFilePaths: [],
    isRated: false,
    parentId: userId,
    assistantId: params.assistantId,
  };
  return { userMessage, pendingAssistant };
}

