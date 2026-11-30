import { describe, expect, test } from 'vitest';
import { act, renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { http, HttpResponse } from 'msw';
import { server } from '@/test/setup';
import { useCreditUsage } from './use-credit-usage';

const createWrapper = () => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
};

const FIXTURE_ME = { totalCredits: 10, periodFrom: '2026-11-01T00:00:00Z' };
const FIXTURE_WORKSPACE = { totalCredits: 100, creditLimit: 1000 };

describe('useCreditUsage', () => {
  test('fetchUsage を呼ぶまでは取得せず、呼ぶと自分とワークスペースの利用量を取得すること', async () => {
    let requestCount = 0;
    server.use(
      http.get('*/api/credit-usage/me', () => {
        requestCount += 1;
        return HttpResponse.json(FIXTURE_ME);
      }),
      http.get('*/api/credit-usage/workspace', () => {
        requestCount += 1;
        return HttpResponse.json(FIXTURE_WORKSPACE);
      })
    );
    const { result } = renderHook(() => useCreditUsage(), { wrapper: createWrapper() });

    expect(result.current.meQuery.fetchStatus).toBe('idle');
    expect(requestCount).toBe(0);

    act(() => result.current.fetchUsage());

    await waitFor(() => {
      expect(result.current.meQuery.data).toEqual(FIXTURE_ME);
      expect(result.current.workspaceQuery.data).toEqual(FIXTURE_WORKSPACE);
    });
    expect(requestCount).toBe(2);
  });
});
