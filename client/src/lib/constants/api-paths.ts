/**
 * API パスの定数（移植元 `core/constants/api-paths.config.ts` に相当）。
 * 画面・hooks・MSW のハンドラーはパス文字列を直書きせず、ここを使う。
 *
 * 移植元との違い:
 * - 移植元は baseUrlInterceptor が `/api` を前置するため値に `/api` を含まないが、
 *   React の api-client はパスをそのままベース URL に連結するため、値に `/api` を含める。
 *   `/auth/...`（ログイン系）は移植元と同じく `/api` を付けない（api-client が認証 API 用のベース URL を使う）。
 * - 移植元で画面ごとに持っていたパス定数（TEMPLATE_LIST_API_PATH・ASSISTANT_LIST_API_PATH・
 *   TRAINING_DATA_API_PATH・USER_LIST_API_PATH）も、画面ごとに足さなくて済むようここへまとめる。
 */

const API_PREFIX = '/api';

export const API_PATHS = {
  // ─── Auth ────────────────────────────────────────────────
  AUTH: {
    LOGIN: '/auth/login',
    LOGIN_KEY: '/auth/login-key',
    LOGOUT: '/auth/logout',
    PASSWORD_RESET: '/auth/password/reset',
    SESSION: `${API_PREFIX}/auth`,
  },

  // ─── Rooms (Sidebar / Chat) ───────────────────────────────
  ROOMS: {
    DEFAULT: `${API_PREFIX}/rooms`,
    LIST: `${API_PREFIX}/rooms`,
    CREATE: `${API_PREFIX}/rooms`,
    REORDER: `${API_PREFIX}/rooms/reorder`,
    BULK_PIN_UPDATE: `${API_PREFIX}/rooms/pin`,
    DETAIL: (roomId: string) => `${API_PREFIX}/rooms/${roomId}`,
    RENAME: (roomId: string) => `${API_PREFIX}/rooms/${roomId}`,
    PIN: (roomId: string) => `${API_PREFIX}/rooms/${roomId}/pin`,
    UNPIN: (roomId: string) => `${API_PREFIX}/rooms/${roomId}/pin`,
    FEEDBACK: (roomId: string) => `${API_PREFIX}/rooms/${roomId}/feedback`,
  },

  // ─── Assistants ───────────────────────────────────────────
  ASSISTANTS: {
    LIST: `${API_PREFIX}/assistants`,
  },

  // ─── Prompt Templates (Chat) ──────────────────────────────
  PROMPT_TEMPLATES: {
    LIST: `${API_PREFIX}/prompt-templates`,
  },

  // ─── Messages ────────────────────────────────────────────
  MESSAGES: {
    LIST: `${API_PREFIX}/messages`,
    CREATE: `${API_PREFIX}/messages`,
    CONTENT: `${API_PREFIX}/messages/content`,
    CONTENTS: `${API_PREFIX}/messages/contents`,
    DETAIL: (id: string) => `${API_PREFIX}/messages/${id}`,
    FEEDBACK: (messageId: string) => `${API_PREFIX}/messages/${messageId}/feedback`,
  },

  // ─── Groups ───────────────────────────────────────────────
  GROUPS: {
    LIST: `${API_PREFIX}/groups`,
  },

  // ─── Shares ───────────────────────────────────────────────
  SHARES: {
    CREATE: `${API_PREFIX}/shares`,
    DELETE: (shareId: string) => `${API_PREFIX}/shares/${shareId}`,
    ACCESS: (shareId: string) => `${API_PREFIX}/shares/${shareId}/access`,
  },

  // ─── Users ───────────────────────────────────────────────
  USERS: {
    PROFILE: `${API_PREFIX}/users/profile`,
  },

  // ─── Token / Credit Usage ─────────────────────────────────
  CREDIT_USAGE: {
    ME: `${API_PREFIX}/credit-usage/me`,
    WORKSPACE: `${API_PREFIX}/credit-usage/workspace`,
  },
  ADMIN_TOKEN_USAGES: {
    LIST: `${API_PREFIX}/admin/token-usages`,
    SUMMARY: `${API_PREFIX}/admin/token-usages/summary`,
  },

  // ─── Admin: Library Tags ──────────────────────────────────
  ADMIN_LIBRARY_TAGS: {
    LIST: `${API_PREFIX}/admin/library-tags`,
    CREATE: `${API_PREFIX}/admin/library-tags`,
    UPDATE: (id: string) => `${API_PREFIX}/admin/library-tags/${id}`,
    DELETE: `${API_PREFIX}/admin/library-tags`,
  },

  // ─── Library ──────────────────────────────────────────────
  LIBRARY: {
    SEARCH: `${API_PREFIX}/libraries/search`,
    LOCAL_TITLE_SOURCES: `${API_PREFIX}/libraries/local-title-sources`,
    DETAIL: (id: string) => `${API_PREFIX}/libraries/${id}`,
  },

  // ─── Libraries (Chat viewer) ──────────────────────────────
  LIBRARIES: {
    TAGS: `${API_PREFIX}/libraries/tags`,
    UPDATE: (libraryId: string) => `${API_PREFIX}/libraries/${libraryId}`,
  },

  // ─── Viewer ───────────────────────────────────────────────
  VIEWER: {
    DETAIL_LIST: (roomId: string) => `${API_PREFIX}/libraries/${roomId}/list`,
    CONTENT: (libraryId: string) => `${API_PREFIX}/libraries/${libraryId}/content`,
  },

  // ─── Admin: Training Data (Indexes) ────────────────────────
  INDEXES: {
    LIST: `${API_PREFIX}/admin/indexes`,
    CREATE: `${API_PREFIX}/admin/indexes`,
    DETAIL: (id: string) => `${API_PREFIX}/admin/indexes/${id}`,
    SYNC: (id: string) => `${API_PREFIX}/admin/indexes/${id}/sync`,
    FILES: (id: string) => `${API_PREFIX}/admin/indexes/${id}/files`,
    FILE: (id: string, fileId: string) => `${API_PREFIX}/admin/indexes/${id}/files/${fileId}`,
    ADDITIONAL_LEARNING_OPERATION: (indexId: string, operationId: string) =>
      `${API_PREFIX}/admin/indexes/${indexId}/additionalLearning/operations/${operationId}`,
    ADDITIONAL_LEARNING_OPERATION_CLOSE: (indexId: string, operationId: string) =>
      `${API_PREFIX}/admin/indexes/${indexId}/additionalLearning/operations/${operationId}/close`,
  },

  // ─── ローカル用サーバー（ローカルの学習先フォルダのファイル操作）────────
  LOCAL_SERVER: {
    /** 接続先の URL と API キーを取る（クラウドの API） */
    ENDPOINT: (endpointId: string) => `${API_PREFIX}/tenants/endpoints/local/${endpointId}`,
    // 以降は接続先の URL に付けるパス。接続先がパスを持っても残すため、先頭に `/` を付けない
    FILES: (indexId: string) => `api/admin/indexes/${indexId}/files`,
    FILE: (indexId: string, fileId: string) => `api/admin/indexes/${indexId}/files/${fileId}`,
    SYNC: (indexId: string) => `api/admin/indexes/${indexId}/sync`,
    // ローカル用サーバーの受け口の綴り（Leaning）に合わせる
    FEEDBACK_LEARNING_ADDITION: (indexId: string, operationId: string) =>
      `api/admin/indexes/${indexId}/additionalLeaning/operations/${operationId}`,
    FEEDBACK_LEARNING_FILES: (indexId: string) =>
      `api/admin/indexes/${indexId}/feedback-learning-files`,
    FEEDBACK_LEARNING_FILE_DELETION: (indexId: string, fileId: string) =>
      `api/admin/indexes/${indexId}/feedback-learning-files/${fileId}/deletion`,
    FILE_DELETION: (indexId: string, fileId: string) =>
      `api/admin/indexes/${indexId}/files/${fileId}/deletion`,
    FILE_DELETION_STATUS: (indexId: string, fileId: string) =>
      `api/admin/indexes/${indexId}/files/${fileId}/deletion-status`,
  },

  ADMIN: {
    GROUPS: {
      LIST: `${API_PREFIX}/admin/groups`,
      DETAIL: (id: string) => `${API_PREFIX}/admin/groups/${id}`,
      USERS: (groupId: string) => `${API_PREFIX}/admin/groups/${groupId}/users`,
      USER_DETAIL: (groupId: string, userId: string) =>
        `${API_PREFIX}/admin/groups/${groupId}/users/${userId}`,
      ASSISTANTS: (groupId: string) => `${API_PREFIX}/admin/groups/${groupId}/assistants`,
      ASSISTANT_DETAIL: (groupId: string, assistantId: string) =>
        `${API_PREFIX}/admin/groups/${groupId}/assistants/${assistantId}`,
      TEMPLATES: (groupId: string) => `${API_PREFIX}/admin/groups/${groupId}/prompt-templates`,
      TEMPLATE_DETAIL: (groupId: string, templateId: string) =>
        `${API_PREFIX}/admin/groups/${groupId}/prompt-templates/${templateId}`,
    },
    /** 選択肢用の全グループ（移植元 ASSISTANT_LIST_API_PATH.OPTIONS_GROUPS） */
    ALL_GROUPS: {
      LIST: `${API_PREFIX}/admin/all-groups`,
    },
    USERS: {
      LIST: `${API_PREFIX}/admin/users`,
      // 移植元（user-list-api.service）は loginId を encodeURIComponent してからパスに入れる
      DETAIL: (loginId: string) => `${API_PREFIX}/admin/users/${encodeURIComponent(loginId)}`,
    },
    ASSISTANTS: {
      LIST: `${API_PREFIX}/admin/assistants`,
      DETAIL: (id: string) => `${API_PREFIX}/admin/assistants/${id}`,
      ENDPOINTS_BY_TYPE: (type: string) => `${API_PREFIX}/admin/assistants/endpoints/${type}`,
      AI_MODELS: `${API_PREFIX}/admin/assistants/AIModels`,
    },
    ASSISTANT_CATEGORIES: {
      LIST: `${API_PREFIX}/admin/assistant-categories`,
      DETAIL: (id: string) => `${API_PREFIX}/admin/assistant-categories/${id}`,
    },
    PROMPT_TEMPLATES: {
      LIST: `${API_PREFIX}/admin/prompt-templates`,
      DETAIL: (id: string) => `${API_PREFIX}/admin/prompt-templates/${id}`,
    },
    TENANTS: {
      GET: `${API_PREFIX}/admin/tenants`,
      UPDATE: (tenantId: string) => `${API_PREFIX}/admin/tenants/${tenantId}`,
      UPDATE_USAGE_LIMIT: (tenantId: string) =>
        `${API_PREFIX}/admin/tenants/${tenantId}/usage-limit`,
      ENDPOINTS: (tenantId: string) => `${API_PREFIX}/admin/tenants/${tenantId}/endpoints`,
      ENDPOINT: (tenantId: string, endpointId: string) =>
        `${API_PREFIX}/admin/tenants/${tenantId}/endpoints/${endpointId}`,
      /** 学習データ画面のエンドポイント選択肢（移植元 TRAINING_DATA_API_PATH.ENDPOINTS_BY_TYPE） */
      ENDPOINTS_BY_TYPE: (type: string) => `${API_PREFIX}/admin/tenants/endpoints/${type}`,
    },
    HISTORIES: {
      LIST: `${API_PREFIX}/admin/histories`,
    },
    FEEDBACK_USERS: {
      LIST: `${API_PREFIX}/admin/feedbackUser`,
    },
    FEEDBACK_MESSAGES: {
      LIST: `${API_PREFIX}/admin/feedbackMessage`,
    },
    FEEDBACK_ROOMS: {
      LIST: `${API_PREFIX}/admin/feedbackRoom`,
    },
    FEEDBACK_LEARNING_FILES: {
      LIST: `${API_PREFIX}/admin/feedback-learning-files`,
      FILE: (indexId: string, fileId: string) =>
        `${API_PREFIX}/admin/feedback-learning-files/${indexId}/${fileId}`,
      LOCAL: (indexId: string, fileId: string) =>
        `${API_PREFIX}/admin/feedback-learning-files/${indexId}/${fileId}/local`,
    },
    LIBRARY: {
      UPDATE: (id: string) => `${API_PREFIX}/libraries/${id}`,
      DELETE: (id: string) => `${API_PREFIX}/libraries/${id}`,
    },
  },
} as const;
