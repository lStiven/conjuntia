import { describe, expect, it } from "vitest";
import { PLATFORM_SECTIONS } from "./sections";

describe("platform sections", () => {
  it("connects every section to its own screen", () => {
    expect(PLATFORM_SECTIONS.map((section) => [section.id, section.to])).toEqual([
      ["communities", "/plataforma/conjuntos"],
      ["create", "/plataforma/crear"],
    ]);
  });
});
