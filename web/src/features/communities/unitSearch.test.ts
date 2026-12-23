import { describe, expect, it } from "vitest";
import { findUnit } from "./unitSearch";

const UNIT = {
  id: "u1",
  tower: "Torre A",
  number: "12B",
  coefficient: "1.000000",
  created_at: "2026-01-01T00:00:00Z",
};

describe("findUnit", () => {
  it("compares tower and number without case or edge spaces", () => {
    expect(findUnit([UNIT], " torre a ", "12b")).toBe(UNIT);
  });

  it("finds nothing when either part differs", () => {
    expect(findUnit([UNIT], "Torre A", "12")).toBeUndefined();
    expect(findUnit([UNIT], "Torre B", "12B")).toBeUndefined();
  });

  it("prefers what was typed exactly over a match that ignores case", () => {
    const lower = { ...UNIT, id: "u2", tower: "torre a" };
    expect(findUnit([lower, UNIT], "Torre A", "12B")).toBe(UNIT);
  });
});
