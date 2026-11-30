import type { MessageVersionInfo } from '@/lib/chat/message-thread';
import type { Assistant } from '@/types/chat/assistant.type';
import type { FileAttachment } from '@/types/chat/file-attachment.type';
import type { MessageListApiItem, MessageListAssistant } from '@/types/chat/message-api.type';
import type { Message, MessageFeedbackRating } from '@/types/chat/message.type';

/** sendMessage の送信オプション。フラグ追加時はここに足す（位置引数を増やさない） */
export interface SendMessageOptions {
  assistantId?: string;
  parentMessageId?: string;
  useWebSearch?: boolean;
  additionalPrompt?: string;
  createLibrary?: boolean;
}

export type MessageLoadError = 'forbidden' | 'general' | null;


export interface MessagesState {
  /** 全バージョンのメッセージ（編集・再生成で増える）。表示するのは `useVisibleMessages` */
  messages: Message[];
  /** GET /api/messages の各メッセージの親子関係。バージョン切り替えの元 */
  messageRecords: MessageListApiItem[];
  /** 部屋で使ったアシスタントの情報（SECURE の接続先など） */
  assistants: MessageListAssistant[];
  /** 兄弟メッセージ（同じ親）のうち表示中のもの。キーは `toMessageGroupKey(parentId)` */
  activeVersionIndex: Map<string, number>;
  isLoading: boolean;
  isGenerating: boolean;
  loadError: MessageLoadError;
  /**
   * アシスタント一覧（`useAssistants`）。ルーム名の自動変更と SECURE の model の取得に使う。
   * store は query cache を読めないため、`useChatActions` が一覧の更新のたびに入れる。
   */
  assistantCatalog: Assistant[];
}

interface MessagesActions {
  setAssistantCatalog: (assistants: Assistant[]) => void;
  clearMessages: () => void;
  loadMessagesForRoom: (roomId: string, isInit?: boolean) => Promise<void>;
  switchVersion: (groupKey: string, direction: 'prev' | 'next') => void;
  getVersionInfo: (message: Message) => MessageVersionInfo | null;
  sendMessage: (
    content: string,
    files: File[] | undefined,
    roomId: string | null,
    attachedFiles: FileAttachment[],
    options?: SendMessageOptions,
  ) => Promise<void>;
  regenerateMessage: (messageContentId: string) => Promise<void>;
  retryMessage: (messageContentId: string) => Promise<void>;
  webSearchRetryMessage: (messageContentId: string) => Promise<void>;
  deleteMessage: (messageId: string) => Promise<void>;
  /** 評価を送る。フィードバック一覧の再取得は呼び出し側（`useChatActions`）が行う */
  rateMessage: (messageId: string, rating: MessageFeedbackRating) => Promise<void>;
  editMessage: (messageId: string, newText: string, roomId: string | null) => Promise<void>;
}

export type MessagesStore = MessagesState & MessagesActions;

