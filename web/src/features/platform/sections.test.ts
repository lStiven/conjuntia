import { describe, expect, it } from "vitest";
import { PLATFORM_SECTIONS, platformPreview } from "./sections";

describe("platform sections", () => {
  it("lists every section, the unfinished ones included, so the menu shows them as coming", () => {
    expect(PLATFORM_SECTIONS.map((section) => [section.id, section.ready])).toEqual([
      ["communities", false],
      ["create", true],
    ]);
  });

  it("finds a preview only for a section that is not connected", () => {
    expect(platformPreview("conjuntos")).toBe("conjuntos");
    // "Crear conjunto" is a real screen now: its old preview path is not found.
    expect(platformPreview("crear")).toBeNull();
    expect(platformPreview("otra")).toBeNull();
  });
});
