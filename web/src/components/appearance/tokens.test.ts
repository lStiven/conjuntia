import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { PALETTES, type Palette } from "./appearance";
import { swatches, type MiniColors } from "./texts";

// Vitest runs from web/. The appearance menu draws each palette in miniature with its own values,
// so they must stay the palette's real ones (design roadmap 2.8). Read from disk because Vitest
// empties every stylesheet it imports, `?raw` too; the change gate runs the whole frontend for a
// change under src/styles/ (scripts/select_tests.py).
const tokens = readFileSync("src/styles/tokens.css", "utf8");
// The menu's entries that are not connected yet soften `--muted` towards the card (V.2).
const menu = readFileSync("src/components/panel-nav/panel-nav.css", "utf8");
const soonShare = Number(
  /color-mix\(in srgb, var\(--muted\) (\d+)%, var\(--surface\)\)/.exec(menu)?.[1] ?? Number.NaN,
);

/** The hex declarations of the first rule whose selector is exactly `selector` (none: empty). */
function block(selector: string): Record<string, string> {
  const start = tokens.indexOf(`${selector} {`);
  if (start < 0) {
    return {};
  }
  const body = tokens.slice(start + selector.length + 2, tokens.indexOf("}", start));
  const values: Record<string, string> = {};
  for (const match of body.matchAll(/(--[\w-]+):\s*(#[0-9a-f]{6})\s*;/gi)) {
    const [, name, value] = match;
    if (name !== undefined && value !== undefined) {
      values[name] = value.toLowerCase();
    }
  }
  return values;
}

function selectors(palette: Palette): { day: string; night: string; system: string } {
  return palette === "senal"
    ? {
        day: ":root",
        night: ':root[data-theme="dark"]',
        system: '  :root:not([data-theme="light"])',
      }
    : {
        day: `:root[data-palette="${palette}"]`,
        night: `:root[data-palette="${palette}"][data-theme="dark"]`,
        system: `  :root[data-palette="${palette}"]:not([data-theme="light"])`,
      };
}

function channel(value: number): number {
  const c = value / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

function luminance(hex: string): number {
  const n = Number.parseInt(hex.slice(1), 16);
  return 0.2126 * channel(n >> 16) + 0.7152 * channel((n >> 8) & 255) + 0.0722 * channel(n & 255);
}

/** `color-mix(in srgb, a share%, b)`: each channel mixed as written, then rounded. */
function mix(a: string, b: string, share: number): string {
  const [x, y] = [Number.parseInt(a.slice(1), 16), Number.parseInt(b.slice(1), 16)];
  const mixed = [16, 8, 0].map((shift) =>
    Math.round((((x >> shift) & 255) * share + ((y >> shift) & 255) * (100 - share)) / 100),
  );
  return `#${mixed.map((c) => c.toString(16).padStart(2, "0")).join("")}`;
}

function contrast(a: string, b: string): number {
  const [x, y] = [luminance(a), luminance(b)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

describe("the palettes in src/styles/tokens.css", () => {
  for (const palette of PALETTES) {
    for (const mode of ["day", "night"] as const) {
      it(`${palette} (${mode}): the miniature draws the palette's own colors`, () => {
        const declared = block(selectors(palette)[mode]);
        const mini: MiniColors = swatches[palette][mode];
        expect({
          bg: declared["--bg"],
          surface: declared["--surface"],
          ink: declared["--ink"],
          accent: declared["--accent"],
          support: declared["--support"],
        }).toEqual(mini);
      });

      it(`${palette} (${mode}): every text color, the states and the menu's "Próximo" reach 4.5:1 on the page and the cards`, () => {
        // State colors are declared once, in Señal's blocks, and shared by every palette.
        const declared = { ...block(selectors("senal")[mode]), ...block(selectors(palette)[mode]) };
        declared["--soon"] = mix(declared["--muted"] ?? "", declared["--surface"] ?? "", soonShare);
        const texts = ["--ink", "--muted", "--accent", "--support", "--ok", "--warn", "--bad"];
        const pairs: [string, string][] = [
          ...[...texts, "--soon"].flatMap((text): [string, string][] => [
            [text, "--surface"],
            [text, "--bg"],
          ]),
          ["--on-accent", "--accent"],
        ];
        const below = pairs
          .map(([text, ground]) => ({
            pair: `${text} on ${ground}`,
            ratio: contrast(declared[text] ?? "#000000", declared[ground] ?? "#000000"),
          }))
          .filter(({ ratio }) => ratio < 4.5);
        expect(below).toEqual([]);
      });
    }
  }

  it("reads how much the menu softens its coming entries", () => {
    expect(soonShare).toBeGreaterThan(0);
    expect(soonShare).toBeLessThanOrEqual(100);
  });

  it("keeps the night values for the system preference equal to the forced night", () => {
    for (const palette of PALETTES) {
      const { night, system } = selectors(palette);
      expect({ palette, values: block(system) }).toEqual({ palette, values: block(night) });
    }
  });
});
