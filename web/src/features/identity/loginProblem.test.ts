import { describe, expect, it } from "vitest";
import { ApiError, NetworkError } from "../../api/client";
import { describeLoginError } from "./loginProblem";
import { waitText } from "./texts";

function rejected(status: number, retryAfter?: string): ApiError {
  const headers = new Headers(retryAfter === undefined ? {} : { "Retry-After": retryAfter });
  return new ApiError(status, { detail: "x" }, headers);
}

describe("describeLoginError", () => {
  it("tells a wrong login to fix the data, without saying which part was wrong", () => {
    const problem = describeLoginError(rejected(401));
    expect(problem.tone).toBe("bad");
    expect(problem.message).toBe(
      "El correo o la contraseña no son correctos. Revísalos e inténtalo de nuevo.",
    );
    expect(problem.waitSeconds).toBeNull();
  });

  it("asks to check the data on a validation error", () => {
    expect(describeLoginError(rejected(422))).toMatchObject({ tone: "bad" });
  });

  it("gives the wait the backend asks for, rounded up to whole minutes", () => {
    const problem = describeLoginError(rejected(429, "700"));
    expect(problem.tone).toBe("warn");
    expect(problem.message).toBe(
      "Hubo demasiados intentos fallidos. Podrás volver a intentarlo en 12 minutos.",
    );
    expect(problem.waitSeconds).toBe(700);
  });

  it.each([[undefined], ["Wed, 21 Oct 2026 07:28:00 GMT"], ["0"], ["-5"]])(
    "does not invent a wait when Retry-After is %s",
    (header) => {
      const problem = describeLoginError(rejected(429, header));
      expect(problem.waitSeconds).toBeNull();
      expect(problem.message).toContain("Espera unos minutos");
    },
  );

  it("says the server could not be reached when there is no answer", () => {
    expect(describeLoginError(new NetworkError(new Error("offline")))).toMatchObject({
      tone: "warn",
      message: "No pudimos conectarnos con el servidor. Revisa tu conexión e inténtalo de nuevo.",
    });
  });

  it.each([[500], [503], [404]])("does not blame the person for a %s", (status) => {
    expect(describeLoginError(rejected(status))).toMatchObject({
      tone: "warn",
      message: "Algo salió mal de nuestro lado. Inténtalo de nuevo en un momento.",
    });
  });

  it("treats anything else that fails the same way", () => {
    expect(describeLoginError(new Error("boom")).tone).toBe("warn");
  });
});

describe("waitText", () => {
  it.each([
    [1, "1 minuto"],
    [60, "1 minuto"],
    [61, "2 minutos"],
    [900, "15 minutos"],
  ])("writes %i seconds as %s", (seconds, text) => {
    expect(waitText(seconds)).toBe(text);
  });
});
