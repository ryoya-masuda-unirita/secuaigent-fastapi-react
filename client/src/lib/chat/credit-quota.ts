import { ApiError } from '@/lib/api-client';

/**
 * server はワークスペースの当月の利用クレジットが上限以上のとき、チャットの送信（メッセージ作成・回答生成・ルーム作成）を
 * このステータスで拒否する（`server/app/core/credit_quota.py`。移植元 CreditQuotaExceededException）。
 * これらの API で 429 を返すのは上限到達だけ。
 */
export const CREDIT_QUOTA_EXCEEDED_STATUS = 429;

// ローカルサーバー（SECURE アシスタントの回答生成先）は絶対 URL で呼ぶ。そこが返す 429 は NAW のクレジット上限ではない
const ABSOLUTE_URL_PATTERN = /^https?:\/\//i;

/** チャットの送信の失敗が、ワークスペースのクレジット上限での拒否か（移植元 isCreditQuotaExceededError） */
export function isCreditQuotaExceededError(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    error.status === CREDIT_QUOTA_EXCEEDED_STATUS &&
    !ABSOLUTE_URL_PATTERN.test(error.path)
  );
}
