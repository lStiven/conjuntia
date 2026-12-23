import { ApiError, NetworkError } from "../../api/client";
import { texts } from "./texts";

/** What was being asked, because a 409 or a 422 means something different for each. */
export type Action = "load" | "register" | "remove" | "lease" | "issue" | "void";

/** The Spanish message of a refusal: the backend's English `detail` is never shown. */
export function describeProblem(error: unknown, action: Action): string {
  const p = texts.problems;
  if (error instanceof NetworkError) {
    return p.offline;
  }
  if (!(error instanceof ApiError)) {
    return p.unknown;
  }
  switch (error.status) {
    case 401:
      return p.sessionEnded;
    case 403:
      return p.forbidden;
    case 404:
      return p.notFound;
    case 409:
      return p.conflict[action];
    case 422:
      return p.refused[action];
    case 429:
      return p.tooMany;
    default:
      return p.unknown;
  }
}

/** The session is over: the way forward is to sign in, not to retry. */
export function sessionEnded(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401;
}
