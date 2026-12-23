import { describe, expect, it } from "vitest";
import { dayOf, instantDay } from "./dates";

describe("dates", () => {
  it("shows a calendar day without moving it across a zone", () => {
    expect(dayOf("2026-11-01")).toMatch(/^1 nov 2026$/);
    expect(dayOf("2026-12-31")).toMatch(/^31 dic 2026$/);
  });

  it("keeps a year below 100 instead of reading it as 19xx", () => {
    expect(dayOf("0050-03-04")).not.toContain("19");
  });

  it("gives back what it cannot read", () => {
    expect(dayOf("pronto")).toBe("pronto");
  });

  it("shows an instant as the day it was in Bogotá", () => {
    // 03:00 UTC on the 21st is still the 20th at 22:00 in Bogotá.
    expect(instantDay("2026-10-21T03:00:00Z")).toMatch(/^20 oct 2026$/);
  });
});
