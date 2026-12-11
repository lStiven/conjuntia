import { describe, expect, it } from "vitest";
import { ApiError, NetworkError } from "../../api/client";
import { describeLoadError } from "./loadProblem";
import { texts } from "./texts";

const error = (status: number, body: unknown) => new ApiError(status, body, new Headers());
const rejection = {
  message: "The file has errors",
  errors: [{ line: 3, message: "Invalid coefficient" }],
  truncated: true,
};

describe("describeLoadError", () => {
  it("says the server could not be reached", () => {
    expect(describeLoadError(new NetworkError(new Error("down"))).message).toBe(
      texts.problems.offline,
    );
  });

  it("falls back to the generic text for anything it does not know", () => {
    expect(describeLoadError(new Error("boom")).message).toBe(texts.problems.unexpected);
    expect(describeLoadError(error(500, "oops")).message).toBe(texts.problems.unexpected);
  });

  it.each([
    [403, texts.problems.forbidden],
    [404, texts.problems.notFound],
    [408, texts.problems.tooSlow],
    [413, texts.problems.tooLarge],
    [415, texts.problems.notCsv],
  ])("answers %i with its own Spanish text", (status, message) => {
    expect(describeLoadError(error(status, null)).message).toBe(message);
  });

  it("sends a 401 to sign in again", () => {
    const problem = describeLoadError(error(401, null));
    expect(problem.signInInstead).toBe(true);
    expect(problem.message).toBe(texts.problems.sessionEnded);
  });

  it("lists the refused rows of a 422 and keeps the truncation flag", () => {
    const problem = describeLoadError(error(422, { detail: rejection }));
    expect(problem.message).toBe(texts.problems.rejected);
    expect(problem.rows).toEqual(rejection.errors);
    expect(problem.truncated).toBe(true);
  });

  it("treats a 422 without a row list as an unreadable file", () => {
    expect(
      describeLoadError(error(422, { detail: [{ loc: [], msg: "x", type: "y" }] })).message,
    ).toBe(texts.problems.invalidFile);
    expect(describeLoadError(error(422, null)).message).toBe(texts.problems.invalidFile);
  });

  it("explains a 409 that would take the total over the limit", () => {
    const problem = describeLoadError(
      error(409, { detail: { message: "Too much", total_coefficient: "100.500000" } }),
    );
    expect(problem.message).toBe(texts.problems.tooMuch("100,500000"));
  });

  it("lists the rows of a 409 that carries a file rejection, and has a text for a plain one", () => {
    expect(describeLoadError(error(409, { detail: rejection })).rows).toEqual(rejection.errors);
    expect(describeLoadError(error(409, { detail: "busy" })).message).toBe(texts.problems.conflict);
    expect(describeLoadError(error(409, null)).message).toBe(texts.problems.conflict);
  });
});
