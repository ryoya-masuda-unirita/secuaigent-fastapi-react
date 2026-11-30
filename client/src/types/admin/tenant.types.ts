import type { PlanResponse, SubscriptionResponse } from '@/types/common';

export type { PlanResponse, SubscriptionResponse };

export interface TenantResourceResponse {
  id: string;
  type: string;
  description: string;
}

export interface TenantInfo {
  deleted: boolean;
  tenantId: string;
  tenantName: string;
  isDeleted: boolean;
  resources: TenantResourceResponse[];
  subscription: SubscriptionResponse;
}

export interface Endpoint {
  id: string;
  tenantId: string;
  endpointName: string;
  type: string;
  endpoint: string;
  apiKey: string;
}

export interface EndpointCreatePayload {
  endpointName: string;
  type: string;
  endpoint: string;
  apiKey: string;
}
