import { ApiError, NetworkError } from "../../api/client";
import { texts } from "./texts";

export interface Problem {
  /** In Spanish: the backend's English `detail` is never shown. */
  readonly message: string;
  /** What helps: signing in, trying again, writing another name, or nothing. */
  readonly remedy: "sign-in" | "retry" | "rename" | "none";
}

const p = texts.problems;

const BY_STATUS: Readonly<Record<number, Problem>> = {
  401: { message: p.sessionEnded, remedy: "sign-in" },
  403: { message: p.forbidden, remedy: "none" },
  404: { message: p.notFound, remedy: "none" },
};

/** Why the gates could not be read. Its 422 is a malformed community id: no such community. */
export function loadProblem(error: unknown): Problem {
  if (error instanceof NetworkError) {
    return { message: p.offline, remedy: "retry" };
  }
  const status = error instanceof ApiError ? error.status : 0;
  return BY_STATUS[status === 422 ? 404 : status] ?? { message: p.unknown, remedy: "retry" };
}

/** Why a gate could not be created: a 409 and a 422 are about the name written. */
export function createProblem(error: unknown): Problem {
  if (error instanceof ApiError && error.status === 409) {
    return { message: p.nameTaken, remedy: "rename" };
  }
  if (error instanceof ApiError && error.status === 422) {
    return { message: p.nameInvalid, remedy: "rename" };
  }
  return loadProblem(error);
}

/** Why something the gate staff needs could not be read; `notFound` names what was asked for. */
export function operateProblem(error: unknown, notFound: string = p.notFound): Problem {
  const status = error instanceof ApiError ? error.status : 0;
  if (status === 403) {
    return { message: p.cannotOperate, remedy: "none" };
  }
  return status === 404 || status === 422
    ? { message: notFound, remedy: "none" }
    : loadProblem(error);
}

/** What was sent and got no clear answer: it may have been saved, so nobody says it was not. */
function sendProblem(error: unknown, byStatus: Readonly<Record<number, string>>, lost: string) {
  const status = error instanceof ApiError ? error.status : 0;
  const message = byStatus[status];
  if (message !== undefined) {
    return { message, remedy: "none" } as const;
  }
  const problem = operateProblem(error);
  return problem.remedy === "retry" ? { ...problem, message: lost } : problem;
}

/** Why a package was not registered. Sending it again would register it twice. */
export function receiveProblem(error: unknown): Problem {
  const words = { 404: texts.form.notFound, 422: p.descriptionInvalid };
  return sendProblem(error, words, p.receiveLost);
}

/** Why a package was not handed over; a 409 never comes here, it closes the panel. */
export function deliverProblem(error: unknown): Problem {
  return sendProblem(error, { 404: p.packageGone, 422: p.receiverLeft }, p.deliverLost);
}

/** Why a visitor's data was not erased. */
export function eraseProblem(error: unknown): Problem {
  return sendProblem(error, { 403: p.cannotErase, 404: p.visitorGone }, p.eraseLost);
}
