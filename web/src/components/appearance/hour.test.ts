import { describe, expect, it } from "vitest";
import { MOMENTS, bogotaMinute, momentAt, skyProgress, themeOf } from "./hour";

const at = (time: string) => {
  const [hours = 0, minutes = 0] = time.split(":").map(Number);
  return hours * 60 + minutes;
};

describe("the hour of Bogotá", () => {
  it("is read from the instant, not from the device's time zone", () => {
    expect(bogotaMinute(new Date("2026-12-28T12:30:00Z"))).toBe(at("07:30"));
    expect(bogotaMinute(new Date("2026-12-28T05:00:00Z"))).toBe(0);
    expect(bogotaMinute(new Date("2026-12-28T04:59:00Z"))).toBe(at("23:59"));
  });
});

describe("the moments of the day", () => {
  it.each([
    ["00:00", "night"],
    ["04:59", "night"],
    ["05:00", "dawn"],
    ["11:00", "dawn"],
    ["11:01", "noon"],
    ["15:00", "noon"],
    ["15:01", "dusk"],
    ["18:00", "dusk"],
    ["18:01", "night"],
  ])("at %s it is %s", (time, moment) => {
    expect(momentAt(at(time))).toBe(moment);
  });

  it("are dark only at night", () => {
    expect(MOMENTS.map(themeOf)).toEqual(["light", "light", "light", "dark"]);
  });
});

describe("the way across the sky", () => {
  it("starts with each day and each night, and is halfway at their middle", () => {
    expect(skyProgress(at("05:00"))).toBe(0);
    expect(skyProgress(at("11:30"))).toBeCloseTo(0.5, 2);
    expect(skyProgress(at("18:00"))).toBeCloseTo(1, 2);
    expect(skyProgress(at("18:01"))).toBe(0);
    expect(skyProgress(at("23:30"))).toBeCloseTo(0.5, 2);
    expect(skyProgress(at("04:59"))).toBeCloseTo(1, 2);
  });
});
