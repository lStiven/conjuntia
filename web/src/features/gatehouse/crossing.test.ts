import { describe, expect, it } from "vitest";
import { ApiError, NetworkError } from "../../api/client";
import { DOCUMENT, failureOf } from "./crossing";
import { operateProblem } from "./problem";

const answered = (status: number, body: unknown) => new ApiError(status, body, new Headers());
const NOT_INSIDE = { detail: { reason: "not_inside" } };

describe("why a crossing was not registered", () => {
  it.each([
    [new NetworkError("x"), { kind: "offline" }],
    [new Error("a bug"), { kind: "server" }],
    [answered(409, NOT_INSIDE), { kind: "refused", reason: "not_inside" }],
    // Only a 409 carries a reason, and what is not one is never taken for one.
    [answered(503, NOT_INSIDE), { kind: "server" }],
    [answered(409, "raw text"), { kind: "server" }],
    [answered(409, null), { kind: "server" }],
    [answered(401, null), { kind: "session" }],
    [answered(403, null), { kind: "forbidden" }],
    [answered(404, null), { kind: "not-found" }],
    [answered(422, null), { kind: "rejected" }],
  ])("reads %s", (error, failure) => {
    expect(failureOf(error)).toEqual(failure);
  });

  it.each([404, 422])("names what was asked for when it is not there (%i)", (status) => {
    expect(operateProblem(answered(status, null), "No está.")).toEqual({
      message: "No está.",
      remedy: "none",
    });
  });
});

describe("a document", () => {
  it.each(["1234", "AB12cd", "12345678901234567890"])("accepts %s", (written) => {
    expect(DOCUMENT.test(written)).toBe(true);
  });

  it.each(["123", "123456789012345678901", "80.123.456", ".1234", "1234.", "ñandú"])(
    "refuses %s",
    (written) => {
      expect(DOCUMENT.test(written)).toBe(false);
    },
  );
});
