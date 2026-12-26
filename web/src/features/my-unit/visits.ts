import type { PassResponse, QrResponse } from "../../api/generated/model";
import { bogotaDay, leaseLastDay } from "../people";
import { momentOf, monthDay, nearDay } from "./dates";
import { texts } from "./texts";

const t = texts.visitors;

export type VisitKind = "qr" | "pass";
export type VisitState = "active" | "used" | "expired" | "void";

/** The QR's text and the same credential in six digits, to type when the camera is no use. */
export interface VisitCredential {
  readonly token: string;
  readonly digits: string;
}

function credentialOf({ token, short_code: digits }: QrResponse | PassResponse) {
  return token === null || digits === null ? null : { token, digits };
}

/** A one-day code or a temporary pass, as the screens list both together. */
export interface Visit {
  readonly id: string;
  readonly kind: VisitKind;
  readonly name: string;
  readonly state: VisitState;
  /** What the row says under the name. */
  readonly detail: string;
  /** What the ticket says about when it serves. */
  readonly terms: string;
  readonly issuedAt: string;
  /** What lets the visitor in; null for who may see the visit but not use it. */
  readonly code: VisitCredential | null;
}

const nameOf = (name: string | null) => name ?? t.erased;

export function visitOfQr(qr: QrResponse, now: Date): Visit {
  const today = bogotaDay(now);
  const day = qr.valid_on === today ? texts.days.today.toLowerCase() : nearDay(qr.valid_on);
  const state: VisitState =
    qr.entered_at !== null
      ? "used"
      : qr.status === "void"
        ? "void"
        : qr.valid_on < today
          ? "expired"
          : "active";
  return {
    id: qr.id,
    kind: "qr",
    name: nameOf(qr.visitor_name),
    state,
    detail:
      qr.entered_at !== null
        ? t.entered(momentOf(qr.entered_at, today))
        : state === "active"
          ? t.qrFor(day)
          : t.was(`el ${monthDay(qr.valid_on)}`),
    terms: t.oneEntry(day),
    issuedAt: qr.issued_at,
    code: credentialOf(qr),
  };
}

export function visitOfPass(pass: PassResponse, now: Date): Visit {
  // A pass ends at a local midnight, like a lease: its last day is the one before.
  const span = t.span(
    monthDay(bogotaDay(new Date(pass.valid_from))),
    monthDay(leaseLastDay(pass.valid_until)),
  );
  return {
    id: pass.id,
    kind: "pass",
    name: nameOf(pass.visitor_name),
    state:
      pass.status === "void"
        ? "void"
        : new Date(pass.valid_until).getTime() <= now.getTime()
          ? "expired"
          : "active",
    detail: t.passFor(span),
    terms: t.manyEntries(span),
    issuedAt: pass.issued_at,
    code: credentialOf(pass),
  };
}

/** Codes and passes together, the newest first. */
export function visitsOf(
  qrs: readonly QrResponse[],
  passes: readonly PassResponse[],
  now: Date,
): Visit[] {
  return [
    ...qrs.map((qr) => visitOfQr(qr, now)),
    ...passes.map((pass) => visitOfPass(pass, now)),
  ].toSorted((a, b) => b.issuedAt.localeCompare(a.issuedAt));
}
