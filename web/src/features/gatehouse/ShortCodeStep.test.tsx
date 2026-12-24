import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  ENTRIES,
  EXITS,
  HOME,
  MAIN,
  alert,
  button,
  heading,
  open,
  pickUnit,
  refuse,
  scan,
  workingCamera,
  type User,
} from "../../../tests/door";
import { server } from "../../../tests/server";
import { loadReader } from "./qrReader";

vi.mock(import("./camera"), { spy: true });
vi.mock(import("./qrReader"), { spy: true });

beforeEach(() => {
  workingCamera();
  vi.mocked(loadReader).mockResolvedValue(() => null); // the camera finds no code
});

const CODE = "Código de 6 números";
const BODY = { gate_id: MAIN.id, unit_id: HOME.id, short_code: "048291" };

async function typeCode(user: User, way: "Entrada" | "Salida", digits = "048291") {
  await scan(user, way);
  await user.click(await button("Escribir el código"));
  await pickUnit(user);
  await user.type(await screen.findByLabelText(CODE), digits);
  await user.click(await button(way === "Entrada" ? "Continuar" : "Registrar salida"));
}

describe("typing a code", () => {
  it("lets a visitor in with the unit and the six digits, and the document if there is one", async () => {
    const { user, sent } = open();
    await typeCode(user, "Entrada");
    expect(await heading("Código escrito")).toHaveFocus();
    expect(sent).toEqual([]);
    await user.type(screen.getByLabelText(/Documento del visitante/), "123456{Enter}");
    await heading("Entra a Torre 2 Apto 504");
    expect(screen.getByText("María Torres")).toBeInTheDocument();
    expect(sent).toEqual([{ to: "entry", body: { ...BODY, document: "123456" } }]);
  });

  it("registers an exit at once", async () => {
    const { user, sent } = open();
    await typeCode(user, "Salida");
    await heading("Sale de Torre 2 Apto 504");
    expect(sent).toEqual([{ to: "exit", body: BODY }]);
  });

  it("keeps only six digits, however they are written", async () => {
    const { user } = open();
    await scan(user);
    await user.click(await button("Escribir el código"));
    await pickUnit(user);
    const field = await screen.findByLabelText(CODE);
    expect(field).toHaveAttribute("inputmode", "numeric");
    expect(field).toHaveValue("");
    expect(field).toHaveAttribute("aria-invalid", "false");
    expect(field).toHaveAccessibleDescription("Solo sirve con la unidad que lo creó.");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    await user.click(field);
    await user.paste(" 048 a291-77");
    expect(field).toHaveValue("048291");
  });

  it("asks for the unit and then for the whole code before sending", async () => {
    const { user, sent } = open();
    await scan(user, "Salida");
    await user.click(await button("Escribir el código"));
    expect(await heading("Escribir el código")).toHaveFocus();
    expect(screen.queryByLabelText(CODE)).not.toBeInTheDocument();
    await user.click(await button("Registrar salida"));
    expect(await alert()).toHaveTextContent("Elige la unidad.");
    await pickUnit(user);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    const field = await screen.findByLabelText(CODE);
    await user.type(field, "04829{Enter}");
    expect(await alert()).toHaveTextContent("El código lleva 6 números.");
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(sent).toEqual([]);
    await user.type(field, "1");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("comes back with the unit and the digits when the unit has no such code", async () => {
    const { user, sent } = open();
    server.use(
      http.post(EXITS, () => HttpResponse.json({ detail: "English" }, { status: 404 }), {
        once: true,
      }),
    );
    await typeCode(user, "Salida");
    expect(await alert()).toHaveTextContent("Ese código no es de esta unidad.");
    expect(screen.queryByText("English")).not.toBeInTheDocument();
    expect(screen.getByLabelText(CODE)).toHaveValue("048291");
    await user.clear(screen.getByLabelText(CODE));
    await user.type(screen.getByLabelText(CODE), "048292{Enter}");
    await heading(/Sale de/);
    expect(sent).toEqual([{ to: "exit", body: { ...BODY, short_code: "048292" } }]);
  });

  it("goes back to the document when the backend refuses it, still with the code", async () => {
    const { user } = open();
    await typeCode(user, "Entrada");
    refuse("post", ENTRIES, 422);
    await user.type(await screen.findByLabelText(/Documento del visitante/), "123456{Enter}");
    expect(await alert()).toHaveTextContent("El documento lleva de 4 a 20 letras o números");
    expect(await heading("Código escrito")).toBeInTheDocument();
  });

  it("says to wait after too many wrong codes, and leaves the intercom at hand", async () => {
    const { user } = open();
    await typeCode(user, "Entrada");
    refuse("post", ENTRIES, 429);
    await user.click(await button("Registrar entrada"));
    await heading("No se confirmó el registro. Demasiados códigos equivocados");
    expect(screen.getByText(/Espera 15 minutos/)).toBeInTheDocument();
    await user.click(await button("Preguntar a la unidad"));
    await heading("Entrada por citófono");
  });

  it.each([
    [401, "No se confirmó el registro. Tu sesión terminó"],
    [403, "No se confirmó el registro. No tienes permiso"],
    [409, "No puede entrar con este código. Este código ya se usó"],
  ])("tells a %i like a scanned code", async (status, title) => {
    const { user } = open();
    await typeCode(user, "Entrada");
    refuse("post", ENTRIES, status, status === 409 ? { reason: "used" } : "English");
    await user.click(await button("Registrar entrada"));
    expect(await heading(title)).toBeInTheDocument();
  });

  it.each([
    ["Entrada", "Sin código, por citófono", "Entrada por citófono"],
    ["Salida", "Sin código, con documento", "Salida con documento"],
  ] as const)("offers the way without a code (%s) and going back", async (way, other, title) => {
    const { user } = open();
    await scan(user, way);
    await user.click(await button("Escribir el código"));
    await user.click(await button(other));
    await heading(title);
    await user.click(await button("Cancelar"));
    await scan(user, way);
    await user.click(await button("Escribir el código"));
    await user.click(await button("Cancelar"));
    expect(await heading("Puerta")).toBeInTheDocument();
  });

  it("never keeps the code on the device, the address or the log", async () => {
    const logs = (["log", "info", "warn", "error", "debug"] as const).map((level) =>
      vi.spyOn(console, level),
    );
    const { user, router } = open();
    await typeCode(user, "Salida");
    await heading(/Sale de/);
    const kept = [
      JSON.stringify([Object.entries(localStorage), Object.entries(sessionStorage)]),
      document.cookie,
      document.body.innerHTML,
      router.state.location.href,
      JSON.stringify(logs.map((log) => log.mock.calls)),
    ].join("\n");
    expect(kept).not.toContain(BODY.short_code);
  });
});
