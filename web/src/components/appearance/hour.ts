import type { Theme } from "./appearance";

/** The four moments of the day that give the app its colors (docs/design/IDENTIDAD_VISUAL.md). */
export const MOMENTS = ["dawn", "noon", "dusk", "night"] as const;
export type Moment = (typeof MOMENTS)[number];

const DAY = 1440;
/** The minute of the day each moment starts at: 5:00, 11:01, 15:01 and 18:01. */
const STARTS: Record<Moment, number> = { dawn: 300, noon: 661, dusk: 901, night: 1081 };

const BOGOTA = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "America/Bogota",
});

/** The minute of the day in Bogotá, whatever the device's own time zone. */
export function bogotaMinute(date: Date): number {
  const [hours, minutes] = BOGOTA.format(date).split(":").map(Number);
  return ((hours ?? 0) % 24) * 60 + (minutes ?? 0);
}

export function momentAt(minute: number): Moment {
  if (minute < STARTS.dawn || minute >= STARTS.night) return "night";
  if (minute < STARTS.noon) return "dawn";
  return minute < STARTS.dusk ? "noon" : "dusk";
}

/** The mode of a moment for whoever chose neither light nor dark. */
export function themeOf(moment: Moment): Theme {
  return moment === "night" ? "dark" : "light";
}

/** How far the sun (or, at night, the moon) is on its way across the sky, from 0 to 1. */
export function skyProgress(minute: number): number {
  const daylight = STARTS.night - STARTS.dawn;
  return momentAt(minute) === "night"
    ? ((minute - STARTS.night + DAY) % DAY) / (DAY - daylight)
    : (minute - STARTS.dawn) / daylight;
}
