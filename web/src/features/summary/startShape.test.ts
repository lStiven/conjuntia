import { afterEach, describe, expect, it, vi } from "vitest";
import { lastStart, rememberStart } from "./startShape";

const blocked = () => {
  throw new Error("blocked");
};

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("the shape of the last start", () => {
  it("is one card until the start has been seen", () => {
    expect(lastStart("c1")).toEqual({ kind: "cards", count: 1 });
  });

  it("is kept per community, also when nothing waited", () => {
    rememberStart("c1", { kind: "matters", count: 0 });
    rememberStart("c2", { kind: "cards", count: 2 });
    expect(lastStart("c1")).toEqual({ kind: "matters", count: 0 });
    expect(lastStart("c2")).toEqual({ kind: "cards", count: 2 });
  });

  it.each(["", "other:2", "matters", "matters:x"])("ignores what it did not write: %j", (kept) => {
    localStorage.setItem("mi-conjunto.start:c1", kept);
    expect(lastStart("c1")).toEqual({ kind: "cards", count: 1 });
  });

  it("never draws more cards than a start can have", () => {
    localStorage.setItem("mi-conjunto.start:c1", "matters:900");
    expect(lastStart("c1").count).toBe(4);
  });

  it("works with the storage blocked", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(blocked);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(blocked);
    expect(() => rememberStart("c1", { kind: "cards", count: 2 })).not.toThrow();
    expect(lastStart("c1")).toEqual({ kind: "cards", count: 1 });
  });
});
