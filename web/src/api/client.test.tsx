import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../../tests/server";
import { restoreSession } from "../auth/restore";
import { getAccessToken, replaceSession, setAccessToken } from "../auth/session";

/** A token shaped like the backend's JWT: only the `sub` claim matters to the client. */
function tokenOf(account: string): string {
  return `h.${btoa(JSON.stringify({ sub: account })).replaceAll("=", "")}.s`;
}
import { ApiError, NetworkError, apiFetch, setSessionRenewal } from "./client";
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

  describe("an expired access token", () => {
    const FRESH = { access_token: "fresh", token_type: "bearer", expires_in: 900 };

    beforeEach(() => {
      setSessionRenewal(restoreSession);
    });

    /** `/health` answers 401 to the old token and 200 to the fresh one. */
    function expireOldToken(): { refreshes: () => number } {
      let refreshes = 0;
      server.use(
        http.post("*/api/identity/refresh", () => {
          refreshes += 1;
          return HttpResponse.json(FRESH);
        }),
        http.get("*/api/health", ({ request }) =>
          request.headers.get("Authorization") === "Bearer fresh"
            ? HttpResponse.json({ status: "ok" })
            : HttpResponse.json({ detail: "Expired" }, { status: 401 }),
        ),
      );
      return { refreshes: () => refreshes };
    }

    it("is renewed with the refresh cookie and the request is repeated once", async () => {
      const { refreshes } = expireOldToken();
      setAccessToken("old");
      expect(await healthHealthGet()).toEqual({ status: "ok" });
      expect(refreshes()).toBe(1);
      expect(getAccessToken()).toBe("fresh");
    });

    it("shares one renewal between simultaneous requests, because the refresh token rotates", async () => {
      const { refreshes } = expireOldToken();
      setAccessToken("old");
      await Promise.all([healthHealthGet(), healthHealthGet(), healthHealthGet()]);
      expect(refreshes()).toBe(1);
    });

    it("renews a request that went out without any token, as after a reload", async () => {
      const { refreshes } = expireOldToken();
      expect(await healthHealthGet()).toEqual({ status: "ok" });
      expect(refreshes()).toBe(1);
    });

    it("answers the original 401 when the session is really over, and asks only once", async () => {
      let refreshes = 0;
      server.use(
        http.post("*/api/identity/refresh", () => {
          refreshes += 1;
          return HttpResponse.json({ detail: "No session" }, { status: 401 });
        }),
        http.get("*/api/health", () => HttpResponse.json({ detail: "Expired" }, { status: 401 })),
      );
      setAccessToken("old");
      expect(await rejection(healthHealthGet())).toMatchObject({ status: 401 });
      expect(refreshes).toBe(1);
      expect(getAccessToken()).toBeNull();
    });

    it("does not repeat the request more than once when the fresh token is refused too", async () => {
      let calls = 0;
      server.use(
        http.post("*/api/identity/refresh", () => HttpResponse.json(FRESH)),
        http.get("*/api/health", () => {
          calls += 1;
          return HttpResponse.json({ detail: "Disabled" }, { status: 401 });
        }),
      );
      setAccessToken("old");
      expect(await rejection(healthHealthGet())).toMatchObject({ status: 401 });
      expect(calls).toBe(2);
    });

    it("repeats a request with the same body it first sent", async () => {
      const bodies: unknown[] = [];
      server.use(
        http.post("*/api/identity/refresh", () => HttpResponse.json(FRESH)),
        http.post("*/api/health", async ({ request }) => {
          bodies.push(await request.json());
          return request.headers.get("Authorization") === "Bearer fresh"
            ? HttpResponse.json({ status: "ok" })
            : HttpResponse.json({ detail: "Expired" }, { status: 401 });
        }),
      );
      setAccessToken("old");
      await apiFetch("/health", { method: "POST", body: JSON.stringify({ title: "Goteras" }) });
      expect(bodies).toEqual([{ title: "Goteras" }, { title: "Goteras" }]);
    });

    it("uses the token another request already renewed, without asking again", async () => {
      let refreshes = 0;
      let release: (() => void) | undefined;
      server.use(
        http.post("*/api/identity/refresh", () => {
          refreshes += 1;
          return HttpResponse.json(FRESH);
        }),
        http.get("*/api/health", async ({ request }) => {
          if (request.headers.get("Authorization") === "Bearer old") {
            await new Promise<void>((resolve) => {
              release = resolve;
            });
            return HttpResponse.json({ detail: "Expired" }, { status: 401 });
          }
          return HttpResponse.json({ status: "ok" });
        }),
      );
      setAccessToken("old");
      const answer = healthHealthGet();
      await vi.waitFor(() => {
        expect(release).toBeDefined();
      });
      setAccessToken("fresh"); // another request renewed while this one was waiting
      release?.();
      expect(await answer).toEqual({ status: "ok" });
      expect(refreshes).toBe(0);
    });

    it("never repeats a request as another account: the renewed token is someone else's", async () => {
      let calls = 0;
      server.use(
        http.post("*/api/identity/refresh", () =>
          HttpResponse.json({ ...FRESH, access_token: tokenOf("bea") }),
        ),
        http.get("*/api/health", () => {
          calls += 1;
          return HttpResponse.json({ detail: "Expired" }, { status: 401 });
        }),
      );
      setAccessToken(tokenOf("ana"));
      expect(await rejection(healthHealthGet())).toMatchObject({ status: 401 });
      expect(calls).toBe(1);
      expect(getAccessToken()).toBeNull();
    });

    it("repeats it when the renewed token is the same account's", async () => {
      server.use(
        http.post("*/api/identity/refresh", () =>
          HttpResponse.json({ ...FRESH, access_token: tokenOf("ana") }),
        ),
        http.get("*/api/health", ({ request }) =>
          request.headers.get("Authorization") === `Bearer ${tokenOf("ana")}`
            ? HttpResponse.json({ status: "ok" })
            : HttpResponse.json({ detail: "Expired" }, { status: 401 }),
        ),
      );
      setAccessToken(`${tokenOf("ana")}x`); // an older token of the same account
      expect(await healthHealthGet()).toEqual({ status: "ok" });
    });

    it("does not repeat a request that waited across a sign-out", async () => {
      let release: (() => void) | undefined;
      let refreshes = 0;
      server.use(
        http.post("*/api/identity/refresh", () => {
          refreshes += 1;
          return HttpResponse.json(FRESH);
        }),
        http.get("*/api/health", async () => {
          await new Promise<void>((resolve) => {
            release = resolve;
          });
          return HttpResponse.json({ detail: "Expired" }, { status: 401 });
        }),
      );
      setAccessToken("old");
      const answer = rejection(healthHealthGet());
      await vi.waitFor(() => {
        expect(release).toBeDefined();
      });
      replaceSession(null); // signed out while the request waited
      release?.();
      expect(await answer).toMatchObject({ status: 401 });
      expect(refreshes).toBe(0);
    });

    it("does not bring a token back when the person signed out while the refresh was pending", async () => {
      let release: (() => void) | undefined;
      server.use(
        http.post("*/api/identity/refresh", async () => {
          await new Promise<void>((resolve) => {
            release = resolve;
          });
          return HttpResponse.json(FRESH);
        }),
        http.get("*/api/health", () => HttpResponse.json({ detail: "Expired" }, { status: 401 })),
      );
      setAccessToken("old");
      const answer = rejection(healthHealthGet());
      await vi.waitFor(() => {
        expect(release).toBeDefined();
      });
      replaceSession(null);
      release?.();
      expect(await answer).toMatchObject({ status: 401 });
      expect(getAccessToken()).toBeNull();
    });

    it("is never attempted for the sign-in itself, whose 401 is its own answer", async () => {
      let refreshes = 0;
      server.use(
        http.post("*/api/identity/refresh", () => {
          refreshes += 1;
          return HttpResponse.json(FRESH);
        }),
        http.post("*/api/identity/token", () =>
          HttpResponse.json({ detail: "Bad credentials" }, { status: 401 }),
        ),
      );
      expect(await rejection(apiFetch("/identity/token", { method: "POST" }))).toMatchObject({
        status: 401,
      });
      expect(refreshes).toBe(0);
    });

    it("is not attempted for a request that was cancelled", async () => {
      let refreshes = 0;
      server.use(
        http.post("*/api/identity/refresh", () => {
          refreshes += 1;
          return HttpResponse.json(FRESH);
        }),
        http.get("*/api/health", () => HttpResponse.json({ detail: "Expired" }, { status: 401 })),
      );
      const controller = new AbortController();
      const answer = apiFetch("/health", { signal: controller.signal });
      controller.abort();
      await rejection(answer);
      expect(refreshes).toBe(0);
    });
  });
});
