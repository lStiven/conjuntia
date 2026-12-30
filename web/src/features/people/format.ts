const ZONE = "America/Bogota";

const LONG = new Intl.DateTimeFormat("es-CO", {
  day: "numeric",
  month: "long",
  year: "numeric",
  timeZone: ZONE,
});
const SHORT = new Intl.DateTimeFormat("es-CO", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: ZONE,
});
const DAY = new Intl.DateTimeFormat("en-CA", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  timeZone: ZONE,
});

/** "12 de marzo de 2021": a UTC instant as the community's calendar day (America/Bogota). */
export function longDay(iso: string): string {
  return LONG.format(new Date(iso));
}

/** "12 mar 2021": without the two "de" of the Colombian form, so it fits on a phone's line. */
export function shortDay(iso: string): string {
  return SHORT.format(new Date(iso)).replaceAll(/\.| de/g, "");
}

/** "2026-03-12": the day an instant falls on in Bogotá, as a date input and the API write it. */
export function bogotaDay(date: Date): string {
  return DAY.format(date);
}

/**
 * The last day of a lease. The backend stores the lease's end as the next local midnight, so
 * the day the person typed is one minute before it.
 */
export function leaseLastDay(validUntil: string): string {
  return bogotaDay(new Date(new Date(validUntil).getTime() - 60_000));
}

/** "AB" from "Ana Beltrán": at most two initials, for the avatar. */
export function initials(fullName: string): string {
  const words = fullName.split(/\s+/).filter((word) => word.length > 0);
  const first = words[0]?.charAt(0) ?? "";
  const second = words.length > 1 ? (words[1]?.charAt(0) ?? "") : "";
  return (first + second).toLocaleUpperCase("es-CO");
}
