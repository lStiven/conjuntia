import { QueryClient } from "@tanstack/react-query";
import { ApiError, NetworkError } from "./client";

const MAX_RETRIES = 3;

/**
 * Retry only what may succeed on its own: no answer at all, or a server error (5xx).
 * A 4xx is the backend's final word (401, 403, 404, 409, 422): retrying repeats it.
 */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (failureCount >= MAX_RETRIES) {
    return false;
  }
  return error instanceof NetworkError || (error instanceof ApiError && error.status >= 500);
}

/** The app's query cache. Mutations keep TanStack Query's default: never retried. */
export function createQueryClient(): QueryClient {
  return new QueryClient({ defaultOptions: { queries: { retry: shouldRetry } } });
}
