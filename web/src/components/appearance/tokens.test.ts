import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { THEMES, type Theme } from "./appearance";
import { MOMENTS, type Moment } from "./hour";

// Vitest runs from web/ and empties every stylesheet it imports, `?raw` too, so they are read
// from disk; the change gate runs the whole frontend for a change under src/styles/
// (scripts/select_tests.py).
const tokens = readFileSync("src/styles/tokens.css", "utf8");
// The menu's entries that are not connected yet soften `--muted` towards the card.
const menu = readFileSync("src/components/panel-nav/panel-nav.css", "utf8");
const soonShare = Number(
  /color-mix\(in srgb, var\(--muted\) (\d+)%, var\(--surface\)\)/.exec(menu)?.[1] ?? Number.NaN,
);

/** The hex declarations of the first rule whose selector is exactly `selector`. */
function block(selector: string): Map<string, string> {
  const start = tokens.indexOf(`\n${selector} {`);
  if (start < 0) {
    throw new Error(`tokens.css has no rule ${selector}`);
  }
  const body = tokens.slice(start, tokens.indexOf("}", start));
  return new Map(
    [...body.matchAll(/(--[\w-]+):\s*(#[0-9a-f]{6})\s*;/gi)].map(([, name = "", value = ""]) => [
      name,
      value,
    ]),
  );
}

/** Every color showing at a moment in a mode, the shared state colors included. */
function colors(moment: Moment, theme: Theme): (name: string) => string {
  const states = block(theme === "dark" ? ':root[data-theme="dark"]' : ":root");
  const own = block(`:root[data-moment="${moment}"][data-theme="${theme}"]`);
  return (name) => {
    const value = own.get(name) ?? states.get(name);
    if (value === undefined) {
      throw new Error(`${name} has no value at ${moment}, ${theme}`);
    }
    return value;
  };
}

const channels = (hex: string) =>
  [1, 3, 5].map((at) => Number.parseInt(hex.slice(at, at + 2), 16) / 255);

function luminance(rgb: readonly number[]): number {
  const [r = 0, g = 0, b = 0] = rgb.map((c) =>
    c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4,
  );
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** The contrast of two colors, the first mixed `share` % over the second as `color-mix` does. */
function contrast(a: string, b: string, share = 100): number {
  const ground = channels(b);
  const mixed = channels(a).map((c, i) => (c * share + (ground[i] ?? 0) * (100 - share)) / 100);
  const [x, y] = [luminance(mixed), luminance(ground)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

const TEXTS = ["--ink", "--muted", "--accent", "--support", "--ok", "--warn", "--bad"];
const GROUNDS = ["--bg", "--surface", "--raised"];

describe.each(MOMENTS)("the colors of %s", (moment) => {
  describe.each(THEMES)("in %s", (theme) => {
    const color = colors(moment, theme);

    it("keep every text at 4.5:1 or more on the page, the cards and the panels", () => {
      const below = GROUNDS.flatMap((ground) =>
        TEXTS.filter((text) => contrast(color(text), color(ground)) < 4.5).map(
          (text) => `${text} on ${ground}`,
        ),
      );
      expect(below).toEqual([]);
      expect(contrast(color("--on-accent"), color("--accent"))).toBeGreaterThanOrEqual(4.5);
    });

    it("keep the menu's coming entries at 4.5:1 or more on their card", () => {
      expect(contrast(color("--muted"), color("--surface"), soonShare)).toBeGreaterThanOrEqual(4.5);
    });

    it("keep the ink at 4.5:1 or more straight on the sky", () => {
      for (const sky of ["--sky-1", "--sky-2", "--sky-3"]) {
        expect(contrast(color("--ink"), color(sky))).toBeGreaterThanOrEqual(4.5);
      }
    });
  });
});
