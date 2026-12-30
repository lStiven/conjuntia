import { describe, expect, it } from "vitest";
import {
  examplesOf,
  inOrder,
  searchUnits,
  towerName,
  towersOf,
  unitName,
  type UnitPlace,
} from "./unitSearch";

const place = (tower: string, number: string): UnitPlace => ({
  id: `${tower}-${number}`,
  tower,
  number,
});
const UNITS = [
  place("A", "101"),
  place("A", "504"),
  place("B", "101"),
  place("B", "504"),
  place("B", "1203"),
];
const found = (typed: string, units: readonly UnitPlace[] = UNITS) =>
  searchUnits(units, typed).found.map((unit) => unit.id);
const exact = (typed: string, units: readonly UnitPlace[] = UNITS) =>
  searchUnits(units, typed).exact.map((unit) => unit.id);

describe("searchUnits", () => {
  it.each(["B 504", "b504", "504 b", " torre B, apto 504 ", "apto. 504 torre b", "B-504"])(
    "finds the unit however it is written: %s",
    (typed) => {
      expect(found(typed)).toEqual(["B-504"]);
      expect(exact(typed)).toEqual(["B-504"]);
    },
  );

  it("finds by the number alone, in every tower", () => {
    expect(found("504")).toEqual(["A-504", "B-504"]);
  });

  it("narrows by the start of the number, not by any part of it", () => {
    expect(found("5")).toEqual(["A-504", "B-504"]);
    expect(found("04")).toEqual([]);
    expect(exact("5")).toEqual([]);
  });

  it("finds a whole tower by its name", () => {
    expect(found("torre b")).toEqual(["B-101", "B-504", "B-1203"]);
  });

  it("gives every unit while nothing, or only a word like «torre», is typed", () => {
    expect(found("  ")).toHaveLength(5);
    expect(exact("  ")).toEqual([]);
    expect(found("tor")).toHaveLength(5);
    expect(exact("torre")).toEqual([]);
  });

  it.each(["torre", "bloque", "interior", "apartamento", "apto", "casa", "unidad", "número"])(
    "does not look for the word «%s»",
    (word) => {
      expect(found(`${word} 1203`)).toEqual(["B-1203"]);
    },
  );

  it("finds nothing for what no unit has", () => {
    expect(found("D 704")).toEqual([]);
    expect(found("#")).toEqual([]);
    expect(found("B 504 7")).toEqual([]);
  });

  it("puts the unit typed whole before the ones that only start like it", () => {
    const houses = [place("", "1"), place("", "10"), place("", "12")];
    expect(found("1", houses)).toEqual(["-1", "-10", "-12"]);
    expect(found("1", houses.toReversed())).toEqual(["-1", "-12", "-10"]);
    expect(exact("1", houses)).toEqual(["-1"]);
  });

  it("tells the tower from the number when both are digits", () => {
    const units = [place("1", "101"), place("1", "201"), place("2", "101")];
    expect(found("1 201", units)).toEqual(["1-201"]);
    expect(found("201 1", units)).toEqual(["1-201"]);
    expect(found("2 101", units)).toEqual(["2-101"]);
    // "1" starts both parts, so it leaves the tower for the word that needs it.
    expect(found("1 12", [place("12", "1")])).toEqual(["12-1"]);
  });

  it("does not ask for accents or capitals, and reads names with several words", () => {
    const units = [place("Torre Ibagué", "12B"), place("Torre Úrsula", "12B")];
    expect(found("ibague 12b", units)).toEqual(["Torre Ibagué-12B"]);
    expect(found("ursula 12b", units)).toEqual(["Torre Úrsula-12B"]);
    expect(found("torre 12", units)).toHaveLength(2);
  });
});

describe("the order of the units", () => {
  it("sorts by tower and then by number, as numbers", () => {
    const units = [place("10", "1"), place("B", "1001"), place("B", "101"), place("2", "1")];
    expect(inOrder(units).map((unit) => unit.id)).toEqual(["2-1", "10-1", "B-101", "B-1001"]);
  });

  it("names each tower once, in the same order", () => {
    const units = ["10", "2", "", "2", "1"].map((tower) => place(tower, "1"));
    expect(towersOf(units)).toEqual(["", "1", "2", "10"]);
  });
});

describe("names", () => {
  it("says «Torre» only before a letter or a number", () => {
    expect(["B", "10", "T1", "Torre B", "Bloque 3"].map(towerName)).toEqual([
      "Torre B",
      "Torre 10",
      "Torre T1",
      "Torre B",
      "Bloque 3",
    ]);
  });

  it("names a unit with or without tower", () => {
    expect(unitName("B", "504")).toBe("Torre B, apto 504");
    expect(unitName("", "12")).toBe("Unidad 12");
  });

  it("takes at most three examples of how the numbers are written", () => {
    expect(examplesOf(UNITS)).toEqual(["101", "504", "1203"]);
    expect(examplesOf([place("A", "1"), place("B", "1")])).toEqual(["1"]);
    expect(examplesOf([])).toEqual([]);
  });
});
