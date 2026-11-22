import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import { createElement, type ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, NetworkError } from "./client";
import { createQueryClient, shouldRetry } from "./queryClient";

describe("query retries", () => {
  it.each([400, 401, 403, 404, 409, 415, 422, 429])("never retry a %i", (status) => {
    expect(shouldRetry(0, new ApiError(status, null, new Headers()))).toBe(false);
  });

  it.each([500, 502, 503])("retry a %i", (status) => {
    expect(shouldRetry(0, new ApiError(status, null, new Headers()))).toBe(true);
  });

  it("retry a request that got no answer", () => {
    expect(shouldRetry(0, new NetworkError(new TypeError("offline")))).toBe(true);
  });

  it("never retry an unexpected failure", () => {
    expect(shouldRetry(0, new SyntaxError("bad JSON"))).toBe(false);
  });

  it("stop after three retries", () => {
    expect(shouldRetry(2, new ApiError(503, null, new Headers()))).toBe(true);
    expect(shouldRetry(3, new ApiError(503, null, new Headers()))).toBe(false);
  });
});

/** How many times a screen's query asks before showing the error, with the app's client. */
async function attempts(error: Error): Promise<number> {
  vi.useFakeTimers();
  const queryFn = vi.fn<() => Promise<never>>().mockRejectedValue(error);
  const queryClient = createQueryClient();
  const { result } = renderHook(() => useQuery({ queryKey: ["probe"], queryFn }), {
    wrapper: ({ children }: { children: ReactNode }) =>
      createElement(QueryClientProvider, { client: queryClient }, children),
  });
  await act(() => vi.runAllTimersAsync()); // skip the backoff between retries
  expect(result.current.isError).toBe(true);
  return queryFn.mock.calls.length;
}

describe("the app's query client", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("asks once when the backend says no", async () => {
    expect(await attempts(new ApiError(404, { detail: "Not found" }, new Headers()))).toBe(1);
  });

  it("asks again, up to three more times, when the server fails", async () => {
    expect(await attempts(new ApiError(503, null, new Headers()))).toBe(4);
  });
});
