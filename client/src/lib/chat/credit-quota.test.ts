import { describe, expect, test } from 'vitest';
import { ApiError } from '@/lib/api-client';
import { isCreditQuotaExceededError } from './credit-quota';

function apiError(status: number, path: string): ApiError {
  return new ApiError({ status, body: null, method: 'POST', path });
}

describe('isCreditQuotaExceededError', () => {
  test('NAW サーバーの 429 はクレジット上限での拒否とみなすこと', () => {
    expect(isCreditQuotaExceededError(apiError(429, '/api/messages/content'))).toBe(true);
    expect(isCreditQuotaExceededError(apiError(429, '/api/rooms'))).toBe(true);
  });

  test('ローカルサーバー（絶対 URL）の 429 はクレジット上限とみなさないこと', () => {
    expect(isCreditQuotaExceededError(apiError(429, 'https://local.test/messages/content'))).toBe(false);
  });

  test('429 以外の失敗や ApiError 以外はクレジット上限とみなさないこと', () => {
    expect(isCreditQuotaExceededError(apiError(500, '/api/messages'))).toBe(false);
    expect(isCreditQuotaExceededError(new Error('HTTP 429'))).toBe(false);
    expect(isCreditQuotaExceededError(null)).toBe(false);
  });
});
