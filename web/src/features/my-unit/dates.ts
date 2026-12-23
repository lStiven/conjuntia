import { bogotaDay } from "../people";
import { texts } from "./texts";

const DAY_MS = 86_400_000;

/** A calendar day (`YYYY-MM-DD`) as an instant that is that same day in every nearby zone. */
const noon = (day: string) => new Date(`${day}T12:00:00Z`);

const inUtc = (options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("es-CO", { ...options, timeZone: "UTC" });
const LONG = inUtc({ day: "numeric", month: "long", year: "numeric" });
const PLAIN = inUtc({ weekday: "long", day: "numeric", month: "long" });
const MONTH_DAY = inUtc({ day: "numeric", month: "long" });
const WEEKDAY = inUtc({ weekday: "short" });
const TIME = new Intl.DateTimeFormat("es-CO", {
  hour: "numeric",
  minute: "2-digit",
  timeZone: "America/Bogota",
});

/** The calendar day `days` after (or before) a day. */
export function addDays(day: string, days: number): string {
  return new Date(noon(day).getTime() + days * DAY_MS).toISOString().slice(0, 10);
}

/** How many days from one calendar day to another. */
export function daysBetween(from: string, to: string): number {
  return Math.round((noon(to).getTime() - noon(from).getTime()) / DAY_MS);
}

/** "30 de junio de 2027". */
export function writtenDay(day: string): string {
  return LONG.format(noon(day));
}

/** "13 de diciembre". */
export function monthDay(day: string): string {
  return MONTH_DAY.format(noon(day));
}

/** "domingo, 13 de diciembre": a day near today, where the weekday says more than the year. */
export function nearDay(day: string): string {
  return PLAIN.format(noon(day));
}

/** "dom": the weekday of a day button. */
export function shortWeekday(day: string): string {
  return WEEKDAY.format(noon(day)).replace(".", "");
}

/** "6:15 p. m.", in Bogotá. */
export function timeOf(instant: string): string {
  return TIME.format(new Date(instant));
}

/** "hoy a las 6:15 p. m.", "ayer a las…" or "el 6 de diciembre a las…", in Bogotá. */
export function momentOf(instant: string, today: string): string {
  const day = bogotaDay(new Date(instant));
  const time = timeOf(instant);
  const t = texts.days;
  if (day === today) {
    return t.todayAt(time);
  }
  return day === addDays(today, -1) ? t.yesterdayAt(time) : t.dayAt(monthDay(day), time);
}

/** The heading of a day in a log: "Hoy", "Ayer" or the day itself. */
export function dayHeading(day: string, today: string): string {
  if (day === today) {
    return texts.days.today;
  }
  return day === addDays(today, -1) ? texts.days.yesterday : nearDay(day);
}
