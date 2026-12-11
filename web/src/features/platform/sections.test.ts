import { describe, expect, it } from "vitest";
import { PLATFORM_SECTIONS } from "./sections";

describe("platform sections", () => {
  it("lists every section, the unfinished ones included, so the menu shows them as coming", () => {
    expect(PLATFORM_SECTIONS.map((section) => [section.id, section.ready])).toEqual([
      ["communities", false],
      ["create", false],
    ]);
  });
});
