import { ApiError, NetworkError } from "../../api/client";
import type { RowErrorResponse, UnitsFileRejection } from "../../api/generated/model";
import type { FileProblem } from "../../components/csv-card/CsvCard";
import { withComma } from "./coefficient";
import { texts } from "./texts";

/** What a refusal means for what the file was for: creating units or changing coefficients. */
export interface Refusals {
  readonly forbidden: string;
  readonly rejected: string;
  readonly tooMuch: (total: string) => string;
}

const NO_ROWS: readonly RowErrorResponse[] = [];

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

/** `{ message, errors: [...], truncated }`: the body that lists the rows of a refused file. */
function isFileRejection(value: unknown): value is UnitsFileRejection {
  return isObject(value) && Array.isArray(value["errors"]) && typeof value["message"] === "string";
}

/** `{ message, total_coefficient }`: the file would take the total over 100 % plus tolerance. */
function totalOf(value: unknown): string | null {
  if (!isObject(value)) {
    return null;
  }
  const total = value["total_coefficient"];
  return typeof total === "string" ? total : null;
}

/** The `detail` of an error body, whatever its shape; undefined when there is none. */
function detailOf(body: unknown): unknown {
  return isObject(body) ? body["detail"] : undefined;
}

/**
 * The Spanish message for what sending a units file answered. The backend's English text is
 * never the message: a refused row keeps its line number (the useful part) and its text is
 * shown apart, marked as a technical detail.
 */
export function describeFileError(error: unknown, refused: Refusals): FileProblem {
  const problems = texts.problems;
  const plain = { rows: NO_ROWS, truncated: false, signInInstead: false } as const;
  if (error instanceof NetworkError) {
    return { ...plain, message: problems.offline };
  }
  if (!(error instanceof ApiError)) {
    return { ...plain, message: problems.unexpected };
  }
  const detail = detailOf(error.body);
  switch (error.status) {
    case 401:
      return { ...plain, signInInstead: true, message: problems.sessionEnded };
    case 403:
      return { ...plain, message: refused.forbidden };
    case 404:
      return { ...plain, message: problems.notFound };
    case 408:
      return { ...plain, message: problems.tooSlow };
    case 413:
      return { ...plain, message: problems.tooLarge };
    case 415:
      return { ...plain, message: problems.notCsv };
    case 409: {
      const total = totalOf(detail);
      if (total !== null) {
        return { ...plain, message: refused.tooMuch(withComma(total)) };
      }
      if (isFileRejection(detail)) {
        return rejection(detail, refused);
      }
      return { ...plain, message: problems.conflict };
    }
    case 422:
      return isFileRejection(detail)
        ? rejection(detail, refused)
        : { ...plain, message: problems.invalidFile };
    default:
      return { ...plain, message: problems.unexpected };
  }
}

function rejection(detail: UnitsFileRejection, refused: Refusals): FileProblem {
  return {
    message: refused.rejected,
    rows: detail.errors,
    truncated: detail.truncated,
    signInInstead: false,
  };
}
