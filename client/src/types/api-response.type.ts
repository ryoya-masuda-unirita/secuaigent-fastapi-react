/**
 * Paginated list response from the API server.
 */
export interface PagedResponse<T> {
  content: T[];
  totalElements: number;
  number: number;
  size: number;
}

/**
 * Standard API success response
 */
export interface ApiResponse<T = unknown> {
  success: boolean;
  data?: T;
  error?: string;
}
