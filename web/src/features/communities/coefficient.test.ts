import { describe, expect, it } from "vitest";
import {
  barWidth,
  distanceToHundred,
  fromMillionths,
  sumCoefficients,
  toMillionths,
  withComma,
} from "./coefficient";

describe("coefficient arithmetic", () => {
  it("reads a decimal string as exact millionths", () => {
    expect(toMillionths("0.412000")).toBe(412_000n);
    expect(toMillionths("100")).toBe(100_000_000n);
    expect(toMillionths("0.05")).toBe(50_000n);
  });

  it("refuses text that is not a plain decimal", () => {
    for (const bad of ["", "abc", "1,5", "-1", "1.1234567", ".5", "1e3"]) {
      expect(toMillionths(bad)).toBeNull();
    }
  });

  it("writes millionths with six decimals", () => {
    expect(fromMillionths(96_420_000n)).toBe("96.420000");
    expect(fromMillionths(5n)).toBe("0.000005");
  });

  it("sums without the float error of 0.1 + 0.2", () => {
    expect(sumCoefficients(["0.100000", "0.200000"])).toBe("0.300000");
    expect(sumCoefficients(["0.398500", "0.398500", "0.421000"])).toBe("1.218000");
    expect(sumCoefficients([])).toBe("0.000000");
  });

  it("gives no sum when one value is not a decimal", () => {
    expect(sumCoefficients(["0.100000", "oops"])).toBeNull();
  });

  it("uses the decimal comma without touching the digits", () => {
    expect(withComma("96.420000")).toBe("96,420000");
  });

  it("measures the gap to 100 % and whether the tolerance covers it", () => {
    expect(distanceToHundred("96.420000", "0.050")).toEqual({
      gap: "3.580000",
      below: true,
      withinTolerance: false,
    });
    expect(distanceToHundred("100.040000", "0.050")).toEqual({
      gap: "0.040000",
      below: false,
      withinTolerance: true,
    });
    expect(distanceToHundred("99.950000", "0.050")?.withinTolerance).toBe(true);
  });

  it("does not judge the tolerance when it is unknown or the total is not a decimal", () => {
    expect(distanceToHundred("99.000000", null)?.withinTolerance).toBeNull();
    expect(distanceToHundred("99.000000", "bad")?.withinTolerance).toBeNull();
    expect(distanceToHundred("bad", "0.050")).toBeNull();
  });

  it("caps the bar at 100 % and builds it from the digits", () => {
    expect(barWidth("96.420000")).toBe("96.420000%");
    expect(barWidth("100.040000")).toBe("100.000000%");
    expect(barWidth("bad")).toBe("0%");
  });
});
