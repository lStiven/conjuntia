const DAY = new Intl.DateTimeFormat("es-CO", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "America/Bogota",
});

/** "1 nov 2026": compact, without the "de" the long Colombian form adds twice. */
function compact(date: Date): string {
  const part = (type: string) => DAY.formatToParts(date).find((p) => p.type === type)?.value ?? "";
  return `${part("day")} ${part("month").replace(".", "")} ${part("year")}`;
}

/** "2026-11-01" as "1 nov 2026": the date is a calendar day, so it never goes through a zone. */
export function dayOf(isoDate: string): string {
  // Parsed from the ISO text, not through `Date.UTC`, which reads the years 0 to 99 as 1900 to 1999.
  const noon = new Date(`${isoDate}T12:00:00Z`);
  return Number.isNaN(noon.getTime()) ? isoDate : compact(noon);
}

/** An instant, as the calendar day it was in Bogotá. */
export function instantDay(isoInstant: string): string {
  return compact(new Date(isoInstant));
}

const TIME = new Intl.DateTimeFormat("es-CO", {
  hour: "numeric",
  minute: "2-digit",
  timeZone: "America/Bogota",
});

/** An instant with its hour in Bogotá: "13 dic 2026, 3:05 p. m.". */
export function instantMoment(isoInstant: string): string {
  return `${instantDay(isoInstant)}, ${TIME.format(new Date(isoInstant))}`;
}
