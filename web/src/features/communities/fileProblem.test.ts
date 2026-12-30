import { describe, expect, it } from "vitest";
import { ApiError, NetworkError } from "../../api/client";
import { describeFileError as describeWith } from "./fileProblem";
import { texts } from "./texts";

const refused = texts.files.update.refused;
const error = (status: number, body: unknown) => new ApiError(status, body, new Headers());
const describeFileError = (failure: unknown) => describeWith(failure, refused);
const rejection = {
  message: "The file has errors",
  errors: [{ line: 3, message: "Invalid coefficient" }],
  truncated: true,
};

describe("describeFileError", () => {
  it("says the server could not be reached", () => {
    expect(describeFileError(new NetworkError(new Error("down"))).message).toBe(
      texts.problems.offline,
    );
  });

  it("falls back to the generic text for anything it does not know", () => {
    expect(describeFileError(new Error("boom")).message).toBe(texts.problems.unexpected);
    expect(describeFileError(error(500, "oops")).message).toBe(texts.problems.unexpected);
  });

  it.each([
    [403, refused.forbidden],
    [404, texts.problems.notFound],
    [408, texts.problems.tooSlow],
    [413, texts.problems.tooLarge],
    [415, texts.problems.notCsv],
  ])("answers %i with its own Spanish text", (status, message) => {
    expect(describeFileError(error(status, null)).message).toBe(message);
  });

  it("sends a 401 to sign in again", () => {
    const problem = describeFileError(error(401, null));
    expect(problem.signInInstead).toBe(true);
    expect(problem.message).toBe(texts.problems.sessionEnded);
  });

  it("lists the refused rows of a 422 and keeps the truncation flag", () => {
    const problem = describeFileError(error(422, { detail: rejection }));
    expect(problem.message).toBe(refused.rejected);
    expect(problem.rows).toEqual(rejection.errors);
    expect(problem.truncated).toBe(true);
    expect(problem.signInInstead).toBe(false);
  });

  it("treats a 422 without a row list as an unreadable file", () => {
    expect(
      describeFileError(error(422, { detail: [{ loc: [], msg: "x", type: "y" }] })).message,
    ).toBe(texts.problems.invalidFile);
    expect(describeFileError(error(422, { detail: { errors: [] } })).message).toBe(
      texts.problems.invalidFile,
    );
    expect(describeFileError(error(422, null)).rows).toEqual([]);
    expect(describeFileError(error(422, null)).message).toBe(texts.problems.invalidFile);
  });

  it("explains a 409 that would take the total over the limit", () => {
    const problem = describeFileError(
      error(409, { detail: { message: "Too much", total_coefficient: "100.500000" } }),
    );
    expect(problem.message).toBe(refused.tooMuch("100,500000"));
  });

  it("lists the rows of a 409 that carries a file rejection, and has a text for a plain one", () => {
    expect(describeFileError(error(409, { detail: rejection })).rows).toEqual(rejection.errors);
    expect(describeFileError(error(409, { detail: "busy" })).message).toBe(texts.problems.conflict);
    expect(describeFileError(error(409, null)).message).toBe(texts.problems.conflict);
  });
});
