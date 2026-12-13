import { afterEach, describe, expect, it, vi } from "vitest";
import { prepareKey, type Operation } from "./operationKeys";

const COMMUNITY = "00000000-0000-4000-8000-00000000c001";
const ACCOUNT = "00000000-0000-4000-8000-00000000a001";
const file = (text: string) => new File([text], "pendientes.csv");

/** A send's key, taken as the request leaves. */
async function keyOf(account: string | null, community: string, operation: Operation, csv: File) {
  return (await prepareKey(account, community, operation, csv)).take();
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("CSV operation keys", () => {
  it("gives the same file the same key until an answer lets it go", async () => {
    const first = await keyOf(ACCOUNT, COMMUNITY, "open", file("a,b\n"));
    const again = await keyOf(ACCOUNT, COMMUNITY, "open", file("a,b\n"));
    expect(again.key).toBe(first.key);
    again.forget();
    expect((await keyOf(ACCOUNT, COMMUNITY, "open", file("a,b\n"))).key).not.toBe(first.key);
  });

  it("an earlier send's answer keeps the key a later send took", async () => {
    const earlier = await keyOf(ACCOUNT, COMMUNITY, "open", file("both\n"));
    const later = await keyOf(ACCOUNT, COMMUNITY, "open", file("both\n"));
    earlier.forget(); // applied, while the later one was told the first was still running
    const retry = await keyOf(ACCOUNT, COMMUNITY, "open", file("both\n"));
    expect(retry.key).toBe(later.key);
  });

  it("a send that is prepared but never leaves takes nothing", async () => {
    const earlier = await keyOf(ACCOUNT, COMMUNITY, "open", file("left\n"));
    await prepareKey(ACCOUNT, COMMUNITY, "open", file("left\n")); // its session changed: not sent
    earlier.forget(); // the earlier send settles, and nobody else took its key
    expect((await keyOf(ACCOUNT, COMMUNITY, "open", file("left\n"))).key).not.toBe(earlier.key);
  });

  it("tells accounts, files, operations and communities apart", async () => {
    const base = await keyOf(ACCOUNT, COMMUNITY, "open", file("a,b\n"));
    const other = [
      await keyOf("00000000-0000-4000-8000-00000000a002", COMMUNITY, "open", file("a,b\n")),
      await keyOf(ACCOUNT, COMMUNITY, "open", file("a,c\n")),
      await keyOf(ACCOUNT, COMMUNITY, "close", file("a,b\n")),
      await keyOf(ACCOUNT, "00000000-0000-4000-8000-00000000c002", "open", file("a,b\n")),
    ];
    for (const key of other) {
      expect(key.key).not.toBe(base.key);
    }
  });

  it("never remembers a key when the account cannot be told", async () => {
    const first = await keyOf(null, COMMUNITY, "open", file("n\n"));
    const second = await keyOf(null, COMMUNITY, "open", file("n\n"));
    expect(second.key).not.toBe(first.key);
    expect(window.sessionStorage.length).toBe(0);
    expect(() => first.forget()).not.toThrow();
  });

  it("a late answer never drops the key of a newer operation of the same file", async () => {
    const older = await keyOf(ACCOUNT, COMMUNITY, "close", file("late\n"));
    older.forget(); // settled, e.g. by a replay after reopening the screen
    const newer = await keyOf(ACCOUNT, COMMUNITY, "close", file("late\n"));
    expect(newer.key).not.toBe(older.key);
    older.forget(); // the first request's own answer arrives only now
    expect((await keyOf(ACCOUNT, COMMUNITY, "close", file("late\n"))).key).toBe(newer.key);
  });

  it("replaces a stored value that is not a valid key", async () => {
    const first = await keyOf(ACCOUNT, COMMUNITY, "open", file("x\n"));
    for (let index = 0; index < window.sessionStorage.length; index += 1) {
      const slot = window.sessionStorage.key(index);
      if (slot !== null) {
        window.sessionStorage.setItem(slot, "not a key!");
      }
    }
    const next = await keyOf(ACCOUNT, COMMUNITY, "open", file("x\n"));
    expect(next.key).toMatch(/^[A-Za-z0-9_-]{1,64}$/);
    expect(next.key).not.toBe(first.key);
  });

  it("still gives a key when storage is blocked, only without remembering it", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "removeItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    const key = await keyOf(ACCOUNT, COMMUNITY, "close", file("a\n"));
    expect(key.key).toMatch(/^[A-Za-z0-9_-]{1,64}$/);
    expect(() => key.forget()).not.toThrow();
  });
});
