import type { MessageListAssistant } from '@/types/chat/message-api.type';

export interface TagItem {
  id: string;
  name: string;
  description?: string;
  updatedAt: string;
}

export interface LibraryTagRef {
  id: string;
  name: string;
}

export interface LibraryGroupRef {
  id: string;
  name: string;
}

export interface LibraryPageItem {
  id: string;
  /** タイトルがローカルにある行は、ローカルから取得したタイトル（取得できなければ空） */
  title: string;
  userId: string;
  updatedAt: string;
  tags: LibraryTagRef[];
  sharedGroups: LibraryGroupRef[];
  /** タイトルがローカルにあるとき、問い合わせ先の接続先を持つアシスタント */
  assistant?: MessageListAssistant | null;
  /** タイトルが secuaigent-server-local にある（NAW の title が目印） */
  titleStoredLocally?: boolean;
  /** タイトルがローカルにあるが、取得できなかった */
  titleUnavailable?: boolean;
}

export interface LibraryListParams {
  page: number;
  size: number;
  title?: string;
  createdBy?: string;
  excludeCreatedBy?: string;
  tagIds?: string[];
  sortBy?: string;
  sortDir?: string;
}

export interface LibraryUpdatePayload {
  name: string;
  tags: string[];
  groups: string[];
}
