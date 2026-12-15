import { useSyncExternalStore } from "react";

/**
 * The viewer's appearance (approved 2026-11-30): day, night or system, and one of four
 * palettes. It is a device preference, stored in localStorage; storage can be missing or
 * throw (private windows, blocked site data), so every access falls back to the defaults.
 */
export const THEMES = ["light", "dark", "system"] as const;
export type Theme = (typeof THEMES)[number];

export const PALETTES = ["senal", "petroleo", "grafito", "violeta"] as const;
export type Palette = (typeof PALETTES)[number];

export interface Appearance {
  readonly theme: Theme;
  readonly palette: Palette;
}

export const DEFAULT_APPEARANCE: Appearance = { theme: "system", palette: "senal" };

export const THEME_KEY = "mi-conjunto.theme";
export const PALETTE_KEY = "mi-conjunto.palette";

let current: Appearance = DEFAULT_APPEARANCE;
const listeners = new Set<() => void>();

function isTheme(value: string | null): value is Theme {
  return THEMES.some((theme) => theme === value);
}

function isPalette(value: string | null): value is Palette {
  return PALETTES.some((palette) => palette === value);
}

function readStored(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStored(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    // The choice still applies to this page; it just is not remembered.
  }
}

/** Reflects the appearance on <html>; the tokens in src/styles react to these attributes. */
function apply(appearance: Appearance): void {
  const { dataset } = document.documentElement;
  if (appearance.theme === "system") {
    delete dataset["theme"];
  } else {
    dataset["theme"] = appearance.theme;
  }
  if (appearance.palette === "senal") {
    delete dataset["palette"];
  } else {
    dataset["palette"] = appearance.palette;
  }
}

/**
 * A change of day or night cross-fades the whole page through the View Transitions API
 * (animated theme switching). Without the API, or with reduced motion, it applies at once. A
 * palette change never uses a view transition: its snapshot would cover the page and take the
 * pointer while the person is still choosing among the palettes. Its colors glide instead, in
 * CSS (registered color properties in tokens.css, design roadmap 2.8).
 */
function applyAnimated(next: Appearance): void {
  const changesTheme = next.theme !== current.theme;
  if (
    !changesTheme ||
    typeof document.startViewTransition !== "function" ||
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  ) {
    apply(next);
    return;
  }
  document.startViewTransition(() => {
    apply(next);
  });
}

function update(next: Appearance, animate = true): void {
  if (animate) {
    applyAnimated(next);
  } else {
    apply(next);
  }
  current = next;
  for (const listener of listeners) {
    listener();
  }
}

/** Reads the stored preference and applies it. Called once before the first render. */
export function loadAppearance(): void {
  const theme = readStored(THEME_KEY);
  const palette = readStored(PALETTE_KEY);
  update(
    {
      theme: isTheme(theme) ? theme : DEFAULT_APPEARANCE.theme,
      palette: isPalette(palette) ? palette : DEFAULT_APPEARANCE.palette,
    },
    false,
  );
  // From the next frame on, a change of palette glides (tokens.css, `data-palette-ready`):
  // the stored palette is painted at once on load, never animated in.
  requestAnimationFrame(() => {
    document.documentElement.dataset["paletteReady"] = "";
  });
}

export function getAppearance(): Appearance {
  return current;
}

export function setTheme(theme: Theme): void {
  writeStored(THEME_KEY, theme);
  update({ ...current, theme });
}

export function setPalette(palette: Palette): void {
  writeStored(PALETTE_KEY, palette);
  update({ ...current, palette });
}

/** Switches between day and night from whatever is showing now, system included. */
export function toggleDayNight(): void {
  const showingNight =
    current.theme === "dark" ||
    (current.theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  setTheme(showingNight ? "light" : "dark");
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useAppearance(): Appearance {
  return useSyncExternalStore(subscribe, getAppearance);
}
