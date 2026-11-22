import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { server } from "../../tests/server";
import { setAccessToken } from "../auth/session";
import { ApiError, NetworkError, apiFetch } from "./client";
import {
  getRulesCommunitiesCommunityIdRulesGet,
  loadUnitsCommunitiesCommunityIdUnitsPost,
  useChangeRulesCommunitiesCommunityIdRulesPatch,
  useGetCommunityCommunitiesCommunityIdGet,
} from "./generated/communities/communities";
import { healthHealthGet } from "./generated/health/health";

const COMMUNITY = "00000000-0000-4000-8000-000000000001";

function echoAuthorization(): void {
  server.use(
    http.get("*/api/health", ({ request }) =>
      HttpResponse.json({ authorization: request.headers.get("Authorization") }),
    ),
  );
}

async function rejection(promise: Promise<unknown>): Promise<unknown> {
  try {
    await promise;
  } catch (error) {
    return error;
  }
  throw new Error("expected the request to fail");
}

function wrapper({ children }: { children: ReactNode }) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
}

describe("API client", () => {
  it("calls the API under /api and resolves a 2xx to its body", async () => {
    server.use(http.get("*/api/health", () => HttpResponse.json({ status: "ok" })));
    expect(await healthHealthGet()).toEqual({ status: "ok" });
  });

  it("encodes path parameters, so an id cannot point the request at another community", async () => {
    let requestedPath = "";
    server.use(
      http.get("*", ({ request }) => {
        requestedPath = new URL(request.url).pathname;
        return HttpResponse.json({ detail: "Community not found" }, { status: 404 });
      }),
    );
    await rejection(getRulesCommunitiesCommunityIdRulesGet("a/../b"));
    expect(requestedPath).toBe("/api/communities/a%2F..%2Fb/rules");
  });

  it("sends the in-memory token as a bearer token", async () => {
    echoAuthorization();
    setAccessToken("abc");
    expect(await apiFetch("/health")).toEqual({ authorization: "Bearer abc" });
  });

  it("sends no Authorization header without a session", async () => {
    echoAuthorization();
    expect(await apiFetch("/health")).toEqual({ authorization: null });
  });

  it("keeps the caller's headers and method", async () => {
    server.use(
      http.post("*/api/health", async ({ request }) =>
        HttpResponse.json({
          contentType: request.headers.get("Content-Type"),
          body: await request.json(),
        }),
      ),
    );
    const answer = await apiFetch("/health", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ a: 1 }),
    });
    expect(answer).toEqual({ contentType: "application/json", body: { a: 1 } });
  });

  it("throws the backend's error answer with its status and body", async () => {
    server.use(
      http.get("*/api/health", () =>
        HttpResponse.json({ detail: "Community not found" }, { status: 404 }),
      ),
    );
    const error = await rejection(apiFetch("/health"));
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 404, body: { detail: "Community not found" } });
  });

  it("resolves an empty 2xx body to null", async () => {
    server.use(http.get("*/api/health", () => new HttpResponse(null, { status: 204 })));
    expect(await apiFetch("/health")).toBeNull();
  });

  it("keeps a body that is not JSON as text", async () => {
    server.use(http.get("*/api/health", () => HttpResponse.text("Bad gateway", { status: 502 })));
    expect(await rejection(apiFetch("/health"))).toMatchObject({
      status: 502,
      body: "Bad gateway",
    });
  });

  it("keeps a body without a Content-Type as text", async () => {
    server.use(http.get("*/api/health", () => new HttpResponse(new TextEncoder().encode("raw"))));
    expect(await apiFetch("/health")).toBe("raw");
  });

  it("keeps the answer's headers, so a 429 can say how long to wait", async () => {
    server.use(
      http.get("*/api/health", () =>
        HttpResponse.json(
          { detail: "Too many failed attempts, try again later" },
          { status: 429, headers: { "Retry-After": "60" } },
        ),
      ),
    );
    const error = await rejection(apiFetch("/health"));
    expect(error).toBeInstanceOf(ApiError);
    expect(error instanceof ApiError && error.headers.get("Retry-After")).toBe("60");
  });

  it("keeps a body announced as JSON but malformed as text", async () => {
    server.use(
      http.get(
        "*/api/health",
        () =>
          new HttpResponse('{"detail": "cut sh', {
            status: 503,
            headers: { "Content-Type": "application/json" },
          }),
      ),
    );
    expect(await rejection(apiFetch("/health"))).toMatchObject({
      status: 503,
      body: '{"detail": "cut sh',
    });
  });

  it("reports a body cut off mid-download as a network error", async () => {
    // The answer's status and headers arrive, then the connection drops while the body is
    // read. MSW cannot split those two steps, so fetch itself is replaced for this test.
    const cutOff = new ReadableStream({
      start(controller) {
        controller.error(new TypeError("connection dropped"));
      },
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(cutOff, { status: 200 }));
    expect(await rejection(apiFetch("/health"))).toBeInstanceOf(NetworkError);
  });

  it("keeps a body that is valid JSON but not announced as JSON as text", async () => {
    server.use(
      http.get(
        "*/api/health",
        () => new HttpResponse('{"detail": "x"}', { headers: { "Content-Type": "text/plain" } }),
      ),
    );
    expect(await apiFetch("/health")).toBe('{"detail": "x"}');
  });

  it("reports a request that got no answer as a network error", async () => {
    server.use(http.get("*/api/health", () => HttpResponse.error()));
    expect(await rejection(apiFetch("/health"))).toBeInstanceOf(NetworkError);
  });

  it("lets a cancelled request fail as an abort, not as a network error", async () => {
    server.use(http.get("*/api/health", () => new Promise<never>(() => undefined)));
    const controller = new AbortController();
    const request = apiFetch("/health", { signal: controller.signal });
    controller.abort();
    const error = await rejection(request);
    expect(error).toMatchObject({ name: "AbortError" });
    expect(error).not.toBeInstanceOf(NetworkError);
  });
});

describe("units CSV upload", () => {
  it("sends the picked file as is, always as text/csv", async () => {
    // Browsers report .csv files with other types (Excel on Windows, or none at all); the
    // backend accepts only text/csv, so the client must force it.
    const csv = 'tower,number,coefficient\nA,101,1.5\nA,"102",2\n';
    let received: { contentType: string | null; body: string } | undefined;
    server.use(
      http.post("*/api/communities/:id/units", async ({ request }) => {
        received = { contentType: request.headers.get("Content-Type"), body: await request.text() };
        return HttpResponse.json(
          { units_created: 2, skipped: [], total_coefficient: "3.500000" },
          { status: 201 },
        );
      }),
    );
    const report = await loadUnitsCommunitiesCommunityIdUnitsPost(
      COMMUNITY,
      new File([csv], "units.csv", { type: "application/vnd.ms-excel" }),
    );
    expect(received).toEqual({ contentType: "text/csv", body: csv });
    expect(report.units_created).toBe(2);
  });
});

describe("generated hooks", () => {
  it("put an error answer in the query's error state, never in its data", async () => {
    server.use(
      http.get("*/api/communities/:id", () =>
        HttpResponse.json({ detail: "Community not found" }, { status: 404 }),
      ),
    );
    const { result } = renderHook(() => useGetCommunityCommunitiesCommunityIdGet(COMMUNITY), {
      wrapper,
    });
    await waitFor(() => {
      expect(result.current.isError).toBe(true);
    });
    expect(result.current.data).toBeUndefined();
    expect(result.current.error).toMatchObject({
      status: 404,
      body: { detail: "Community not found" },
    });
  });

  it("run onError, not onSuccess, when the backend rejects a change", async () => {
    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json({ detail: "Another change holds the lock" }, { status: 409 }),
      ),
    );
    const onSuccess = vi.fn<() => void>();
    const onError = vi.fn<(error: unknown) => void>();
    const { result } = renderHook(
      () => useChangeRulesCommunitiesCommunityIdRulesPatch({ mutation: { onSuccess, onError } }),
      { wrapper },
    );
    result.current.mutate({ communityId: COMMUNITY, data: { min_notice_days: 20 } });
    await waitFor(() => {
      expect(onError).toHaveBeenCalledOnce();
    });
    expect(onSuccess).not.toHaveBeenCalled();
    expect(onError.mock.calls[0]?.[0]).toMatchObject({ status: 409 });
  });
});
