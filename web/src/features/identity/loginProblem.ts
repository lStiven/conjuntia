import { ApiError, NetworkError } from "../../api/client";
import { texts, waitText } from "./texts";

export interface LoginProblem {
  /** `bad` for something the person must fix, `warn` for something that is not their doing. */
  readonly tone: "bad" | "warn";
  readonly message: string;
  /** How long the backend asks to wait (429 `Retry-After`), when it said so. */
  readonly waitSeconds: number | null;
}

/** `Retry-After` as whole seconds; an HTTP date or anything else is not a wait we can show. */
function retryAfterSeconds(headers: Headers): number | null {
  const value = headers.get("Retry-After");
  if (value === null || !/^\d+$/.test(value)) {
    return null;
  }
  const seconds = Number.parseInt(value, 10);
  return seconds > 0 ? seconds : null;
}

/**
 * The Spanish message for what the login answered. The backend says the same 401 for a wrong
 * password, an unknown email and a disabled account, so neither do we tell them apart.
 */
export function describeLoginError(error: unknown): LoginProblem {
  const problems = texts.login.problems;
  if (error instanceof NetworkError) {
    return { tone: "warn", message: problems.offline, waitSeconds: null };
  }
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return { tone: "bad", message: problems.wrongCredentials, waitSeconds: null };
    }
    if (error.status === 422) {
      return { tone: "bad", message: problems.invalidInput, waitSeconds: null };
    }
    if (error.status === 429) {
      const waitSeconds = retryAfterSeconds(error.headers);
      return {
        tone: "warn",
        message:
          waitSeconds === null
            ? problems.tooManyAttemptsNoWait
            : problems.tooManyAttempts(waitText(waitSeconds)),
        waitSeconds,
      };
    }
  }
  return { tone: "warn", message: problems.unexpected, waitSeconds: null };
}
