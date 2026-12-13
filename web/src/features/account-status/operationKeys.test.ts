import { afterEach, describe, expect, it, vi } from "vitest";
import { operationKey } from "./operationKeys";

const COMMUNITY = "00000000-0000-4000-8000-00000000c001";
const file = (text: string) => new File([text], "pendientes.csv");

afterEach(() => {
  vi.restoreAllMocks();
});

describe("CSV operation keys", () => {
  it("gives the same file the same key until an answer lets it go", async () => {
    const first = await operationKey(COMMUNITY, "open", file("a,b\n"));
    const again = await operationKey(COMMUNITY, "open", file("a,b\n"));
    expect(again.key).toBe(first.key);
    first.forget();
    expect((await operationKey(COMMUNITY, "open", file("a,b\n"))).key).not.toBe(first.key);
  });

  it("tells files, operations and communities apart", async () => {
    const base = await operationKey(COMMUNITY, "open", file("a,b\n"));
    const other = [
      await operationKey(COMMUNITY, "open", file("a,c\n")),
      await operationKey(COMMUNITY, "close", file("a,b\n")),
      await operationKey("00000000-0000-4000-8000-00000000c002", "open", file("a,b\n")),
    ];
    for (const key of other) {
      expect(key.key).not.toBe(base.key);
    }
  });

  it("replaces a stored value that is not a valid key", async () => {
    const first = await operationKey(COMMUNITY, "open", file("x\n"));
    for (let index = 0; index < window.sessionStorage.length; index += 1) {
      const slot = window.sessionStorage.key(index);
      if (slot !== null) {
        window.sessionStorage.setItem(slot, "not a key!");
      }
    }
    const next = await operationKey(COMMUNITY, "open", file("x\n"));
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
    const key = await operationKey(COMMUNITY, "close", file("a\n"));
    expect(key.key).toMatch(/^[A-Za-z0-9_-]{1,64}$/);
    expect(() => key.forget()).not.toThrow();
  });
});
