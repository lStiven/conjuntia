import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getSessionGeneration, replaceSession, setAccessToken } from "../../auth/session";
import { tokenSettled } from "./tokenSettled";

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
  setAccessToken(null);
});

/** Whether the promise has resolved, after letting pending callbacks run. */
async function isDone(promise: Promise<void>): Promise<boolean> {
  const pending = Symbol("pending");
  const first = Promise.race([promise, vi.advanceTimersByTimeAsync(0).then(() => pending)]);
  return (await first) !== pending;
}

describe("waiting for a token before an upload", () => {
  it("does not wait when there is a token", async () => {
    setAccessToken("token");
    expect(await isDone(tokenSettled(getSessionGeneration(), Date.now() + 10_000))).toBe(true);
  });

  it("waits while another request renews the token, and goes on when it arrives", async () => {
    setAccessToken(null);
    const waiting = tokenSettled(getSessionGeneration(), Date.now() + 10_000);
    expect(await isDone(waiting)).toBe(false);
    setAccessToken("renewed");
    expect(await isDone(waiting)).toBe(true);
  });

  it("stops waiting when the session changes, even with no token", async () => {
    setAccessToken(null);
    const waiting = tokenSettled(getSessionGeneration(), Date.now() + 10_000);
    replaceSession(null); // the person signed out
    expect(await isDone(waiting)).toBe(true);
  });

  it("gives up at the deadline when no renewal comes", async () => {
    setAccessToken(null);
    const waiting = tokenSettled(getSessionGeneration(), Date.now() + 10_000);
    await vi.advanceTimersByTimeAsync(9_999);
    expect(await isDone(waiting)).toBe(false);
    await vi.advanceTimersByTimeAsync(1);
    expect(await isDone(waiting)).toBe(true);
  });

  it("a deadline already past ends the wait at once", async () => {
    setAccessToken(null);
    const waiting = tokenSettled(getSessionGeneration(), Date.now() - 1);
    expect(await isDone(waiting)).toBe(true);
  });
});
