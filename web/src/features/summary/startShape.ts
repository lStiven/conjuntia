/**
 * What the start of a community showed last time on this device, so its loading state draws the
 * same number of cards and never promises one that does not come (author, 2026-12-29). Only a
 * kind and a number are kept, never what the cards said.
 */
export interface StartShape {
  /** `matters`: the administrator's row, 0 when all is calm. `cards`: everyone else's. */
  readonly kind: "matters" | "cards";
  readonly count: number;
}

/** Before the first visit: one card, the least any start has. */
const UNKNOWN: StartShape = { kind: "cards", count: 1 };
const MOST = 4;

const keyOf = (communityId: string) => `mi-conjunto.start:${communityId}`;

export function lastStart(communityId: string): StartShape {
  let kept: string | null = null;
  try {
    kept = localStorage.getItem(keyOf(communityId));
  } catch {
    // Storage blocked: as if this were the first visit.
  }
  const [kind, number] = (kept ?? "").split(":");
  const count = Number(number);
  if ((kind !== "matters" && kind !== "cards") || !Number.isInteger(count)) {
    return UNKNOWN;
  }
  return { kind, count: Math.min(Math.max(count, 0), MOST) };
}

export function rememberStart(communityId: string, { kind, count }: StartShape) {
  try {
    localStorage.setItem(keyOf(communityId), `${kind}:${count.toString()}`);
  } catch {
    // Not remembered: the next loading state draws one card.
  }
}
