import type {
  FeedbackLearningFile,
  LearningRequestDispatch,
  LocalLearningConnection,
  TrainingDataApiItem,
} from '@/types/training-data.types';

/** 学習ファイルを特定するキー。ローカルのファイルは、見つけたときの接続先も持つ */
export type LearningFileKey = Pick<FeedbackLearningFile, 'id' | 'indexId'> & {
  connection?: LocalLearningConnection;
};

/** 確認した学習データが、確定までの間に変わった（ダイアログで確認し直させる） */
export class LearningTargetsChangedError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'LearningTargetsChangedError';
  }
}

/** 複数の処理の失敗をまとめたもの（tsconfig の lib に `AggregateError` が無いため自前で持つ） */
export class LearningErrors extends Error {
  readonly errors: unknown[];

  constructor(errors: unknown[], message: string) {
    super(message);
    this.name = 'LearningErrors';
    this.errors = errors;
  }
}

/** 別のタブ・選び直しで、この操作が終わった */
export class LearningOperationEndedError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'LearningOperationEndedError';
  }
}

/** 学習先へ追加学習を送る関数。ローカルなら追加したファイル、クラウドなら受領した学習ファイルを返す */
export type AddLearning = (
  indexId: string,
  operationId: string,
  connection?: LocalLearningConnection | null,
  dispatch?: LearningRequestDispatch,
) => Promise<FeedbackLearningFile | void>;

/**
 * 途中の操作。段階は次の順に進む。
 * prepare（対象の確認）→ add（送信前）→ verify-add（送った・結果確認中）→ reflect-add（ローカルの記録中）
 * → delete（旧データの削除中）→ confirm-delete（削除対象が変わった・再確認待ち）
 */
export interface PendingOperation {
  /** 学習先が無かった行への追加（旧データを消さない） */
  additionOnly: boolean;
  operationId: string;
  /** 新しい学習先。null は解除 */
  destinationIndexId: string | null;
  /** 削除が残っている旧データ */
  remaining: LearningFileKey[];
  phase: 'prepare' | 'add' | 'verify-add' | 'reflect-add' | 'delete' | 'confirm-delete';
  retryWithSameOperationId?: boolean;
  /** サーバー側の後片付けが未完了（クラウドの 503 `LEARNING_OPERATION_CLEANUP_PENDING`） */
  cleanupPending?: boolean;
  added?: FeedbackLearningFile;
  /** 追加を送った接続先。null はクラウド、undefined は未決定 */
  destinationConnection?: LocalLearningConnection | null;
  /** 削除を送ったが、消えたのを確かめていない旧データ */
  sentDeletes?: LearningFileKey[];
}

/** 結果が分からないまま選び直した追加（後で結果を照会して片付ける） */
export interface DetachedAddition {
  operationId: string;
  indexId: string;
  connection?: LocalLearningConnection | null;
  added?: FeedbackLearningFile;
}

export interface OperationState {
  pending: PendingOperation | null;
  detached: DetachedAddition[];
}

export interface LearningFiles {
  folders: Map<string, TrainingDataApiItem>;
  connections: Map<string, LocalLearningConnection>;
  files: FeedbackLearningFile[];
}

/** クラウドの操作の状態（server `FeedbackLearningOperationStateResponse.state`） */
export type CloudOperationState =
  | 'UNOBSERVED'
  | 'RUNNING'
  | 'UNKNOWN'
  | 'LEGACY_UNKNOWN'
  | 'RETRYABLE'
  | 'CLEANUP_PENDING'
  | 'SUCCEEDED'
  | 'CLOSED';
