import { ApiError, NetworkError } from "../../api/client";
import { texts } from "./texts";

/** What a failed step tells the person, and whether the way on is to sign in again. */
export interface OnboardingProblem {
  readonly message: string;
  readonly signIn: boolean;
}

const p = texts.problems;

function common(error: unknown): OnboardingProblem | null {
  if (error instanceof NetworkError) {
    return { message: p.network, signIn: false };
  }
  if (error instanceof ApiError && error.status === 401) {
    return { message: p.sessionEnded, signIn: true };
  }
  if (error instanceof ApiError && error.status === 403) {
    return { message: p.forbidden, signIn: false };
  }
  return null;
}

function statusOf(error: unknown): number | null {
  return error instanceof ApiError ? error.status : null;
}

/**
 * `POST /communities`. The backend's English `detail` is never shown: a 409 is the NIT already
 * registered, a 422 a field the rules refuse (most often the NIT's check digit).
 */
export function describeCommunityError(error: unknown): OnboardingProblem {
  const known = common(error);
  if (known !== null) {
    return known;
  }
  const status = statusOf(error);
  if (status === 409) {
    return { message: p.nitTaken, signIn: false };
  }
  if (status === 422) {
    return { message: p.communityInvalid, signIn: false };
  }
  return { message: p.failed, signIn: false };
}

/** `POST /identity/invitations`. Its 409 (the address has an account) is not a problem: the
 * caller goes on to assign the person, so it never reaches this function. */
export function describeInviteError(error: unknown): OnboardingProblem {
  const known = common(error);
  if (known !== null) {
    return known;
  }
  return {
    message: statusOf(error) === 422 ? p.personInvalid : p.failed,
    signIn: false,
  };
}

/**
 * `POST /communities/{id}/administrators`. Its 409 covers three causes in one English text
 * (no account yet, document registered, account already linked), so the message names all three
 * instead of guessing from the wording.
 */
export function describeAssignError(error: unknown): OnboardingProblem {
  const known = common(error);
  if (known !== null) {
    return known;
  }
  const status = statusOf(error);
  if (status === 404) {
    return { message: p.communityGone, signIn: false };
  }
  if (status === 409) {
    return { message: p.assignConflict, signIn: false };
  }
  if (status === 422) {
    return { message: p.personInvalid, signIn: false };
  }
  return { message: p.failed, signIn: false };
}

/** Whether an invitation was refused because the address already has an account. */
export function hasAccountAlready(error: unknown): boolean {
  return statusOf(error) === 409;
}
