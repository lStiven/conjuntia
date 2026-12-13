import { ApiError, NetworkError } from "../../api/client";
import { texts } from "./texts";

/** What was being asked, because the same status means different things for each. */
export type Action = "load" | "register" | "close" | "lease" | "invite" | "coefficient" | "search";

export interface Problem {
  readonly message: string;
  /** The session is over: the way forward is to sign in, not to retry. */
  readonly signInInstead: boolean;
}

/** The HTTP status of a rejected request, or null when there was none (offline, other error). */
export function statusOf(error: unknown): number | null {
  return error instanceof ApiError ? error.status : null;
}

/**
 * The Spanish message for an answer. The backend's English `detail` is never the message: a 409
 * or a 422 of these routes names several causes in one text, so the screen names them itself.
 */
export function describeProblem(error: unknown, action: Action): Problem {
  const p = texts.problems;
  if (error instanceof NetworkError) {
    return { message: p.offline, signInInstead: false };
  }
  if (!(error instanceof ApiError)) {
    return { message: p.unknown, signInInstead: false };
  }
  switch (error.status) {
    case 401:
      return { message: p.sessionEnded, signInInstead: true };
    case 403:
      return { message: p.forbidden[action], signInInstead: false };
    case 404:
      return { message: p.notFound[action], signInInstead: false };
    case 409:
      return { message: p.conflict[action], signInInstead: false };
    case 422:
      return { message: p.refused[action], signInInstead: false };
    case 429:
      return { message: p.tooMany, signInInstead: false };
    default:
      return { message: p.unknown, signInInstead: false };
  }
}
