import { Link } from "@tanstack/react-router";
import { ApiError, NetworkError } from "../../api/client";
import type { Permission } from "../../api/generated/model";
import { StateShape } from "../../components/shapes";
import { PERMISSION_ORDER, PERMISSION_SHORT, texts, type Action } from "./texts";

const t = texts;

export type Feedback = {
  readonly ok: boolean;
  readonly message: string;
  readonly signIn?: boolean;
} | null;

/** What a refused request says, in Spanish: never the backend's English text. */
export function describe(error: unknown, action: Action): Feedback {
  const p = t.problems;
  if (error instanceof NetworkError) {
    return { ok: false, message: p.offline };
  }
  if (!(error instanceof ApiError)) {
    return { ok: false, message: p.unknown };
  }
  switch (error.status) {
    case 401:
      return { ok: false, message: p.sessionEnded, signIn: true };
    case 403:
      return { ok: false, message: p.forbidden[action] };
    case 404:
      return { ok: false, message: p.notFound[action] };
    case 409:
      return { ok: false, message: p.conflict[action] };
    case 422:
      return { ok: false, message: p.refused[action] };
    case 429:
      return { ok: false, message: p.tooMany };
    default:
      return { ok: false, message: p.unknown };
  }
}

export function statusOf(error: unknown): number | null {
  return error instanceof ApiError ? error.status : null;
}

export function FeedbackLine({ feedback }: { feedback: Feedback }) {
  if (feedback === null) {
    return null;
  }
  return feedback.ok ? (
    <output className="notice ok">
      <StateShape shape="ok" />
      <span>{feedback.message}</span>
    </output>
  ) : (
    <p className="notice warn" role="alert">
      <StateShape shape="warn" />
      <span>
        {feedback.message} {feedback.signIn === true && <Link to="/ingresar">{t.signIn}</Link>}
      </span>
    </p>
  );
}

const dayFormat = new Intl.DateTimeFormat("es-CO", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "America/Bogota",
});
export const day = (iso: string) => dayFormat.format(new Date(iso));
/** An assignment's `valid_until` is the next local midnight: the last day is the one before. */
export const lastDay = (iso: string) =>
  day(new Date(new Date(iso).getTime() - 60_000).toISOString());

/** The permissions of a role in one line: "Todos los permisos", or the short names. */
export function summaryOf(permissions: readonly Permission[]): string {
  if (PERMISSION_ORDER.every((permission) => permissions.includes(permission))) {
    return t.roles.all;
  }
  const sorted = PERMISSION_ORDER.filter((permission) => permissions.includes(permission));
  return sorted.length === 0
    ? t.roles.nobody
    : sorted.map((permission) => PERMISSION_SHORT[permission]).join(", ");
}
