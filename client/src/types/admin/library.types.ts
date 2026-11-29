import type { MessageListAssistant } from '@/types/chat/message-api.type';

export interface LibraryItem {
  id: string;
  name: string;
  tags: string[];
  createdDate: Date;
  creator: string;
  contentType: 'document' | 'video' | 'image' | 'audio' | 'other';
  description?: string;
  fileSize?: number;
  fileUrl?: string;
  thumbnailUrl?: string;
  isPublic?: boolean;
  lastModifiedDate?: Date;
  version?: string;
}

export interface TagItem {
  id: string;
  name: string;
  description?: string;
  updatedAt: string;
}

export interface LibraryFilter {
  user?: string;
  tag?: string;
  contentType?: string;
  search?: string;
  dateFrom?: Date;
  dateTo?: Date;
}

export interface LibraryPagination {
  page: number;
  pageSize: number;
  totalItems: number;
  totalPages: number;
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

export interface LibraryListResponse {
  data: LibraryItem[];
  total: number;
  page: number;
  pageSize: number;
}
