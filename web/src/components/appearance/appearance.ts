import { useSyncExternalStore } from "react";
import { bogotaMinute, momentAt, themeOf, type Moment } from "./hour";

/**
 * The viewer's appearance (visual identity approved 2026-12-28): the hour of Bogotá gives the
 * colors, and the person only chooses between light and dark; until they do, the hour decides
 * that too. The choices are device preferences, stored in localStorage; storage can be missing or
 * throw (private windows, blocked site data), so every access falls back to the hour.
 */
export const THEMES = ["light", "dark"] as const;
export type Theme = (typeof THEMES)[number];

export interface Appearance {
  /** What is showing: the person's choice or, without one, the hour's. */
  readonly theme: Theme;
  readonly moment: Moment;
  /** The minute of the day in Bogotá. */
  readonly minute: number;
  /** The person stopped the landscape's movement. */
  readonly paused: boolean;
}

export const THEME_KEY = "mi-conjunto.theme";
export const PAUSED_KEY = "mi-conjunto.scene-paused";

const MINUTE_MS = 60_000;

let chosen: Theme | null = null;
let paused = false;
const clockMinute = () => bogotaMinute(new Date());
let readMinute = clockMinute;
let current: Appearance = appearanceNow();
const listeners = new Set<() => void>();

function appearanceNow(): Appearance {
  const minute = readMinute();
  const moment = momentAt(minute);
  return { theme: chosen ?? themeOf(moment), moment, minute, paused };
}

function isTheme(value: string | null): value is Theme {
  return THEMES.some((theme) => theme === value);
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

/** Shows the hour and the choices of now on <html>; the tokens react to these attributes. */
function refresh(): void {
  current = appearanceNow();
  const { dataset } = document.documentElement;
  dataset["moment"] = current.moment;
  dataset["theme"] = current.theme;
  for (const listener of listeners) {
    listener();
  }
}

/** Reads the stored choices and applies them. Called once before the first render. */
export function loadAppearance(): void {
  const theme = readStored(THEME_KEY);
  chosen = isTheme(theme) ? theme : null;
  paused = readStored(PAUSED_KEY) === "true";
  refresh();
  // From the next frame on, a change of color glides (tokens.css, `data-appearance-ready`): the
  // first colors are painted at once on load, never animated in.
  requestAnimationFrame(() => {
    document.documentElement.dataset["appearanceReady"] = "";
  });
}

/** Keeps the colors at the hour: every minute, and when a tab left in the background comes back. */
export function followTheHour(): () => void {
  const timer = setInterval(refresh, MINUTE_MS);
  document.addEventListener("visibilitychange", refresh);
  return () => {
    clearInterval(timer);
    document.removeEventListener("visibilitychange", refresh);
  };
}

/** Reads the hour from somewhere else (the development viewer, a test), or from the clock again. */
export function setMinuteSource(read: (() => number) | null): void {
  readMinute = read ?? clockMinute;
  refresh();
}

export function setTheme(theme: Theme): void {
  writeStored(THEME_KEY, theme);
  chosen = theme;
  refresh();
}

export function setPaused(next: boolean): void {
  writeStored(PAUSED_KEY, String(next));
  paused = next;
  refresh();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useAppearance(): Appearance {
  return useSyncExternalStore(subscribe, () => current);
}
