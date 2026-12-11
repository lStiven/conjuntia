import { describe, expect, it } from "vitest";
import { visiblePlatformSections } from "./sections";

describe("platform sections", () => {
  it("shows the unfinished ones only in development", () => {
    expect(visiblePlatformSections(false)).toEqual([]);
    expect(visiblePlatformSections(true).map((section) => section.id)).toEqual([
      "communities",
      "create",
    ]);
  });
});
