import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "../../tests/server";
import { restoreSession } from "./restore";
import { getAccessToken, setAccessToken } from "./session";

describe("restoreSession", () => {
  it("keeps the session it has and asks nothing", async () => {
    setAccessToken("in-memory");
    // No handler is registered: a request would fail the test (onUnhandledFrame: error).
    expect(await restoreSession()).toBe(true);
    expect(getAccessToken()).toBe("in-memory");
  });

  it("gets a new access token from the refresh cookie, with the CSRF header", async () => {
    let csrf: string | null = null;
    server.use(
      http.post("*/api/identity/refresh", ({ request }) => {
        csrf = request.headers.get("X-Requested-With");
        return HttpResponse.json({ access_token: "fresh", token_type: "bearer", expires_in: 900 });
      }),
    );
    expect(await restoreSession()).toBe(true);
    expect(getAccessToken()).toBe("fresh");
    expect(csrf).toBe("mi-conjunto");
  });

  it.each([
    ["no session (401)", () => HttpResponse.json({ detail: "No session" }, { status: 401 })],
    ["a refused request (403)", () => HttpResponse.json({ detail: "Refused" }, { status: 403 })],
    ["a server error (500)", () => HttpResponse.json({ detail: "boom" }, { status: 500 })],
    ["no connection", () => HttpResponse.error()],
  ])("fails closed on %s", async (_name, answer) => {
    server.use(http.post("*/api/identity/refresh", answer));
    expect(await restoreSession()).toBe(false);
    expect(getAccessToken()).toBeNull();
  });

  it("shares one request between simultaneous callers, so the rotating token is used once", async () => {
    let requests = 0;
    server.use(
      http.post("*/api/identity/refresh", () => {
        requests += 1;
        return HttpResponse.json({ access_token: "fresh", token_type: "bearer", expires_in: 900 });
      }),
    );
    const results = await Promise.all([restoreSession(), restoreSession(), restoreSession()]);
    expect(results).toEqual([true, true, true]);
    expect(requests).toBe(1);
  });

  it("asks again after a failure, so signing in later is not blocked by an old answer", async () => {
    server.use(
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "No session" }, { status: 401 }),
      ),
    );
    expect(await restoreSession()).toBe(false);
    server.use(
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ access_token: "later", token_type: "bearer", expires_in: 900 }),
      ),
    );
    expect(await restoreSession()).toBe(true);
    expect(getAccessToken()).toBe("later");
  });
});
