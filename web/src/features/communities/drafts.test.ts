import { afterEach, describe, expect, it } from "vitest";
import { forgetDrafts } from "./drafts";

const KEY = "mi-conjunto:rules-drafts:c1";

describe("forgetDrafts", () => {
  afterEach(() => window.sessionStorage.clear());

  it("removes what a save sent and keeps what was typed since", () => {
    window.sessionStorage.setItem(
      KEY,
      JSON.stringify({ min_notice_days: "20", coefficient_tolerance: "0.1" }),
    );
    forgetDrafts("c1", { min_notice_days: "20", coefficient_tolerance: "0.05" });
    expect(JSON.parse(window.sessionStorage.getItem(KEY) ?? "null")).toEqual({
      coefficient_tolerance: "0.1",
    });
  });

  it("forgets the whole entry when everything stored was sent", () => {
    window.sessionStorage.setItem(KEY, JSON.stringify({ min_notice_days: "20" }));
    forgetDrafts("c1", { min_notice_days: "20" });
    expect(window.sessionStorage.getItem(KEY)).toBeNull();
  });
});
