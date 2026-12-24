import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  CARS,
  ENTRIES,
  EXITS,
  GATES,
  MAIN,
  TOKEN,
  alert,
  button,
  heading,
  open,
  refuse,
  scan,
  stop,
  workingCamera,
} from "../../../tests/door";
import { server } from "../../../tests/server";

vi.mock(import("./camera"), { spy: true });
vi.mock(import("./qrReader"), { spy: true });

beforeEach(workingCamera);

const OTHER = { id: "other", name: "Portería sur" };

describe("scanning a code", () => {
  it("lets a visitor in, with no document when it is left empty", async () => {
    const { user, sent } = open();
    await scan(user);
    expect(await heading("Código leído")).toHaveFocus();
    expect(stop).toHaveBeenCalledOnce();
    expect(sent).toEqual([]);
    await user.click(await button("Registrar entrada"));
    expect(await heading("Entra a Torre 2 Apto 504")).toHaveFocus();
    expect(screen.getByText("María Torres")).toBeInTheDocument();
    expect(screen.getByText(/^Hoy, .* · Portería principal$/)).toBeInTheDocument();
    expect(sent).toEqual([{ to: "entry", body: { gate_id: MAIN.id, token: TOKEN } }]);
    await user.click(await button("Escanear otro"));
    await heading("Código leído");
    await user.click(await button("Cancelar"));
    await heading("Puerta");
  });

  it("sends the document when it is typed, once it is well written", async () => {
    const { user, sent } = open();
    await scan(user);
    const field = await screen.findByLabelText("Documento del visitante (opcional)");
    await user.type(field, "12{Enter}");
    expect(await alert()).toHaveTextContent("También puedes dejarlo vacío.");
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(sent).toEqual([]);
    await user.type(field, "3456");
    expect(field).toHaveAttribute("aria-invalid", "false");
    await user.click(await button("Registrar entrada"));
    await heading(/Entra a/);
    expect(sent).toEqual([
      { to: "entry", body: { gate_id: MAIN.id, token: TOKEN, document: "123456" } },
    ]);
    await user.click(await button("Volver a la puerta"));
    await heading("Puerta");
  });

  it("goes back to the document when the backend refuses it", async () => {
    const { user } = open();
    await scan(user);
    refuse("post", ENTRIES, 422);
    await user.type(await screen.findByLabelText(/Documento del visitante/), "123456{Enter}");
    expect(await alert()).toHaveTextContent("El documento lleva de 4 a 20 letras o números");
    expect(screen.getByLabelText(/Documento del visitante/)).toHaveValue("123456");
  });

  it("registers an exit as soon as the code is read", async () => {
    const { user, sent } = open();
    await scan(user, "Salida");
    expect(await heading("Sale de Torre 2 Apto 504")).toBeInTheDocument();
    expect(screen.getByText("Visitante con código")).toBeInTheDocument();
    expect(sent).toEqual([{ to: "exit", body: { gate_id: MAIN.id, token: TOKEN } }]);
  });

  it("says it is registering while the answer comes", async () => {
    const { user } = open();
    const { promise: held, resolve: release } = Promise.withResolvers<undefined>();
    server.use(
      http.post(EXITS, async () => {
        await held;
        return HttpResponse.json({ tower: "", number: "12" });
      }),
    );
    await scan(user, "Salida");
    await heading("Registrando…");
    release(undefined);
    expect(await heading("Sale de Unidad 12")).toBeInTheDocument();
  });

  it.each([
    ["used", "Este código ya se usó"],
    ["void", "Este código fue anulado"],
    ["expired", "Este código está vencido"],
    ["not_yet", "Todavía no es la fecha"],
    ["issuer_lost_access", "Ya no es válido"],
  ])("refuses an entry: %s", async (reason, title) => {
    const { user } = open();
    await scan(user);
    refuse("post", ENTRIES, 409, { reason });
    await user.click(await button("Registrar entrada"));
    expect(await heading(`No puede entrar con este código. ${title}`)).toHaveFocus();
    await user.click(await button("Preguntar a la unidad"));
    await heading("Entrada por citófono");
  });

  it("refuses an exit nobody entered for, and offers the document", async () => {
    const { user } = open();
    refuse("post", EXITS, 409, { reason: "not_inside" });
    await scan(user, "Salida");
    await heading("No se registró la salida. No hay una entrada con este código");
    await user.click(await button("Registrar con documento"));
    expect(await heading("Salida con documento")).toBeInTheDocument();
  });

  it.each([404, 422])("does not recognise a code answered with %i", async (status) => {
    const { user } = open();
    await scan(user);
    refuse("post", ENTRIES, status);
    await user.click(await button("Registrar entrada"));
    await heading("No puede entrar con este código. No reconocemos este código");
    expect(screen.queryByText("English")).not.toBeInTheDocument();
    await user.click(await button("Volver a la puerta"));
    await heading("Puerta");
  });

  it("asks for the gate again when it is the gate that is gone", async () => {
    const { user } = open();
    await scan(user);
    refuse("post", ENTRIES, 404);
    server.use(http.get(GATES, () => HttpResponse.json([CARS, OTHER])));
    await user.click(await button("Registrar entrada"));
    expect(await screen.findByText("¿En qué portería estás?")).toBeInTheDocument();
  });

  it.each([
    [401, "Tu sesión terminó"],
    [403, "No tienes permiso"],
  ])("does not blame the code for a %i", async (status, title) => {
    const { user } = open();
    await scan(user);
    refuse("post", ENTRIES, status);
    await user.click(await button("Registrar entrada"));
    await heading(`No se confirmó el registro. ${title}`);
    expect(screen.queryAllByRole("link", { name: "Ingresar" })).toHaveLength(
      status === 401 ? 1 : 0,
    );
    expect(screen.queryByRole("button", { name: "Preguntar a la unidad" })).not.toBeInTheDocument();
  });

  it.each([
    [500, "English"],
    [409, "English"],
    [409, { reason: "something-new" }],
    [409, null],
    [409, {}],
  ])("offers to try again after an answer it does not know (%i)", async (status, detail) => {
    const { user } = open();
    await scan(user);
    refuse("post", ENTRIES, status, detail);
    await user.click(await button("Registrar entrada"));
    await heading("No se confirmó el registro. Algo falló");
    expect(await button("Intentar de nuevo")).toBeInTheDocument();
  });

  it("sends the same again after losing the connection, and explains a code used by that try", async () => {
    const { user, sent } = open();
    await scan(user);
    const bodies: unknown[] = [];
    server.use(
      http.post(ENTRIES, async ({ request }) => {
        bodies.push(await request.json());
        return bodies.length === 1
          ? HttpResponse.error()
          : HttpResponse.json({ detail: { reason: "used" } }, { status: 409 });
      }),
    );
    await user.type(await screen.findByLabelText(/Documento/), "123456{Enter}");
    await heading("No se confirmó el registro. Sin conexión");
    await user.click(await button("Intentar de nuevo"));
    await heading(/Este código ya se usó/);
    expect(screen.getByText(/su entrada ya quedó registrada/)).toBeInTheDocument();
    const body = { gate_id: MAIN.id, token: TOKEN, document: "123456" };
    expect(bodies).toEqual([body, body]);
    expect(sent).toEqual([]);
  });

  it("never keeps the code or the document on the device, the address or the log", async () => {
    const logs = (["log", "info", "warn", "error", "debug"] as const).map((level) =>
      vi.spyOn(console, level),
    );
    const { user, router } = open();
    await scan(user);
    await user.type(await screen.findByLabelText(/Documento/), "80123456{Enter}");
    await heading(/Entra a/);
    const kept = JSON.stringify([
      Object.entries(localStorage),
      Object.entries(sessionStorage),
      document.cookie,
    ]);
    const said = JSON.stringify(logs.map((log) => log.mock.calls));
    for (const secret of [TOKEN, "80123456"]) {
      expect(kept).not.toContain(secret);
      expect(said).not.toContain(secret);
      expect(router.state.location.href).not.toContain(secret);
      expect(document.body.innerHTML).not.toContain(secret);
    }
  });
});
