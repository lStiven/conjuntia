import { ApiError, NetworkError } from "../../api/client";
import type { RowErrorResponse } from "../../api/generated/model";
import { texts } from "./texts";

export interface Problem {
  readonly message: string;
  /** The rows the backend refused, when the whole file was rejected. */
  readonly rows: readonly RowErrorResponse[];
  readonly truncated: boolean;
  /** The session is over: the way forward is to sign in, not to retry. */
  readonly signInInstead: boolean;
}

/**
 * The session that started an upload ended (sign-out, or another account signed in) before the
 * request left: it is never sent, so it can never run as the next person.
 */
export class SessionChanged extends Error {
  override readonly name = "SessionChanged";
}

/** What was being asked, because the same status means different things for each. */
export type Action = "file" | "register" | "close";

const NO_ROWS: readonly RowErrorResponse[] = [];

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

interface FileRejection {
  readonly errors: readonly RowErrorResponse[];
  readonly truncated: boolean;
}

/** `{ message, errors: [...], truncated }`: the body that lists the rows of a refused file. */
function isFileRejection(value: unknown): value is FileRejection {
  return (
    isObject(value) &&
    Array.isArray(value["errors"]) &&
    typeof value["message"] === "string" &&
    typeof value["truncated"] === "boolean"
  );
}

/**
 * The Spanish message for what an account status request answered. The backend's English text
 * is never the message: a refused row keeps its line number and its text is shown apart, marked
 * as a technical detail.
 */
export function describeError(error: unknown, action: Action): Problem {
  const problems = texts.problems;
  const plain = { rows: NO_ROWS, truncated: false, signInInstead: false } as const;
  if (error instanceof NetworkError) {
    return { ...plain, message: problems.offline };
  }
  if (error instanceof SessionChanged) {
    return { ...plain, signInInstead: true, message: problems.sessionEnded };
  }
  if (!(error instanceof ApiError)) {
    return { ...plain, message: problems.unexpected };
  }
  switch (error.status) {
    case 401:
      return { ...plain, signInInstead: true, message: problems.sessionEnded };
    case 403:
      return { ...plain, message: problems.forbidden };
    case 404:
      return { ...plain, message: problems.notFound };
    case 408:
      return { ...plain, message: problems.tooSlow };
    case 413:
      return { ...plain, message: problems.tooLarge };
    case 415:
      return { ...plain, message: problems.notCsv };
    case 409:
      return {
        ...plain,
        message: action === "close" ? problems.alreadyClosed : problems.fileConflict,
      };
    case 422: {
      if (action === "register") {
        return { ...plain, message: problems.invalidItem };
      }
      const detail = isObject(error.body) ? error.body["detail"] : undefined;
      return isFileRejection(detail)
        ? {
            message: problems.rejected,
            rows: detail.errors,
            truncated: detail.truncated,
            signInInstead: false,
          }
        : { ...plain, message: problems.invalidFile };
    }
    case 400:
      return { ...plain, message: problems.invalidFile };
    default:
      return { ...plain, message: problems.unexpected };
  }
}
