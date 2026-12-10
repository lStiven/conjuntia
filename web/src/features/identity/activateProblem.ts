import { ApiError, NetworkError } from "../../api/client";
import { texts } from "./texts";

export interface ActivateProblem {
  readonly message: string;
  /** The account exists already: the way forward is to sign in, not to retry. */
  readonly signInInstead: boolean;
  /** The invitation cannot work any more: retrying the same link is pointless. */
  readonly linkDead: boolean;
}

/** Whether a body is `{ detail: "text" }`: a domain rule's refusal, not a validation list. */
function hasTextDetail(body: unknown): boolean {
  if (typeof body !== "object" || body === null || !("detail" in body)) {
    return false;
  }
  const detail: unknown = body.detail;
  return typeof detail === "string";
}

/** The Spanish message for what the activation answered; the backend's English text is never shown. */
export function describeActivateError(error: unknown): ActivateProblem {
  const problems = texts.activate.problems;
  const plain = { signInInstead: false, linkDead: false } as const;
  if (error instanceof NetworkError) {
    return { ...plain, message: problems.offline };
  }
  if (error instanceof ApiError) {
    if (error.status === 404) {
      return { ...plain, linkDead: true, message: problems.invalidInvitation };
    }
    if (error.status === 409) {
      return { ...plain, signInInstead: true, message: problems.alreadyHasAccount };
    }
    if (error.status === 422) {
      // The password rule answers with a text; a list is FastAPI's own validation, which here
      // can only be a token that is not one: a mangled link.
      const isText = hasTextDetail(error.body);
      return isText
        ? { ...plain, message: problems.weakPassword }
        : { ...plain, linkDead: true, message: problems.invalidInvitation };
    }
  }
  return { ...plain, message: problems.unexpected };
}
