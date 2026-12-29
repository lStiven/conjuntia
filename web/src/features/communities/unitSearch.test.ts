import { describe, expect, it } from "vitest";
import { filterUnits, findUnit, towersOf } from "./unitSearch";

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
    expect(findUnit([lower, UNIT], " Torre A ", " 12B ")).toBe(UNIT);
  });
});

describe("towersOf", () => {
  it("names each tower once, in the order a person counts them", () => {
    const units = ["10", "2", "", "2", "1"].map((tower) => Object.assign({}, UNIT, { tower }));
    expect(towersOf(units)).toEqual(["", "1", "2", "10"]);
  });
});

describe("filterUnits", () => {
  const other = { ...UNIT, id: "u2", tower: "Torre B", number: "112" };

  it("keeps everything while nothing is asked", () => {
    expect(filterUnits([UNIT, other], { tower: null, number: "  " })).toEqual([UNIT, other]);
  });

  it("keeps the tower asked for, exactly", () => {
    expect(filterUnits([UNIT, other], { tower: "Torre B", number: "" })).toEqual([other]);
    expect(filterUnits([UNIT, other], { tower: "torre b", number: "" })).toEqual([]);
  });

  it("matches any part of the number, without case or edge spaces", () => {
    expect(filterUnits([UNIT, other], { tower: null, number: " 12b " })).toEqual([UNIT]);
    expect(filterUnits([UNIT, other], { tower: null, number: "12" })).toEqual([UNIT, other]);
  });
});
