import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  BY_DOCUMENT,
  CARS,
  GATES,
  MAIN,
  MANAGER,
  MOVEMENTS,
  REMEMBERED,
  TOKEN,
  alert,
  button,
  heading,
  id,
  movement,
  open,
  refuse,
  scan,
  workingCamera,
  type User,
} from "../../../tests/door";
import { COMMUNITY_ID } from "../../../tests/fixtures";
import { server } from "../../../tests/server";

vi.mock(import("./camera"), { spy: true });
vi.mock(import("./qrReader"), { spy: true });

beforeEach(workingCamera);

describe("which gate the device is at", () => {
  it("needs no question when there is only one", async () => {
    open();
    expect(await heading("Puerta")).toHaveFocus();
    expect(await screen.findByText("Portería principal")).toBeInTheDocument();
    expect(screen.queryByText("¿En qué portería estás?")).not.toBeInTheDocument();
    expect(localStorage.getItem(REMEMBERED)).toBeNull();
  });

  it("asks once, remembers the id, and lets it be changed", async () => {
    const { user, sent } = open({ gates: [MAIN, CARS] });
    expect(await screen.findByRole("region", { name: "¿En qué portería estás?" })).toBeVisible();
    expect(screen.queryByRole("button", { name: /Escanear/ })).not.toBeInTheDocument();
    await user.click(await button("Portería vehicular"));
    expect(localStorage.getItem(REMEMBERED)).toBe(CARS.id);

    const place = await button(/Portería vehicular.*Cambiar de portería/);
    expect(place).toHaveAttribute("aria-expanded", "false");
    await user.click(place);
    expect(place).toHaveAttribute("aria-expanded", "true");
    const list = screen.getByRole("list", { name: "¿En qué portería estás?" });
    expect(within(list).getByRole("button", { name: "Portería vehicular" })).toHaveAttribute(
      "aria-current",
      "true",
    );
    expect(within(list).getByRole("button", { name: "Portería principal" })).not.toHaveAttribute(
      "aria-current",
    );
    await user.click(within(list).getByRole("button", { name: "Portería principal" }));
    expect(screen.queryByRole("list", { name: "¿En qué portería estás?" })).not.toBeInTheDocument();
    expect(await button(/Portería principal.*Cambiar de portería/)).toHaveFocus();
    expect(localStorage.getItem(REMEMBERED)).toBe(MAIN.id);

    await scan(user, "Salida");
    await heading(/Sale de/);
    expect(sent).toEqual([{ to: "exit", body: { gate_id: MAIN.id, token: TOKEN } }]);
  });

  it.each<[string, (user: User, place: HTMLElement) => Promise<void>, boolean]>([
    ["its own button", (user, place) => user.click(place), true],
    ["Escape", (user) => user.keyboard("{Escape}"), true],
    ["a touch elsewhere", (user) => user.click(screen.getByRole("heading", { level: 1 })), false],
    ["the keyboard going past the list", (user) => user.tab({ shift: true }), false],
  ])("closes the choice with %s, without changing it", async (_how, leave, focused) => {
    localStorage.setItem(REMEMBERED, CARS.id);
    const { user } = open({ gates: [MAIN, CARS] });
    const place = await button(/Cambiar de portería/);
    expect(place).toHaveAttribute("aria-expanded", "false");
    await user.click(place);
    expect(screen.getByRole("button", { name: "Portería principal" })).toBeInTheDocument();
    await leave(user, place);
    expect(screen.queryByRole("button", { name: "Portería principal" })).not.toBeInTheDocument();
    expect(place).toHaveAttribute("aria-expanded", "false");
    expect(document.activeElement === place).toBe(focused);
    expect(localStorage.getItem(REMEMBERED)).toBe(CARS.id);
  });

  it("leaves Escape and the focus alone once it is closed", async () => {
    localStorage.setItem(REMEMBERED, CARS.id);
    const { user } = open({ gates: [MAIN, CARS] });
    await user.click(await button(/Cambiar de portería/));
    const title = await heading("Puerta");
    await user.click(title);
    title.focus();
    await user.keyboard("{Escape}");
    expect(title).toHaveFocus();
  });

  it("keeps the choice open while the keyboard goes through it", async () => {
    localStorage.setItem(REMEMBERED, CARS.id);
    const { user } = open({ gates: [MAIN, CARS] });
    await user.click(await button(/Cambiar de portería/));
    await user.tab();
    expect(screen.getByRole("button", { name: "Portería principal" })).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(localStorage.getItem(REMEMBERED)).toBe(MAIN.id);
  });

  it("asks again when the remembered gate is not in the list", async () => {
    localStorage.setItem(REMEMBERED, id("dead"));
    open({ gates: [MAIN, CARS] });
    expect(await screen.findByText("¿En qué portería estás?")).toBeInTheDocument();
  });

  it("still works when the device keeps nothing", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    const { user } = open({ gates: [MAIN, CARS] });
    await user.click(await button("Portería vehicular"));
    expect(await button(/Escanear código/)).toBeInTheDocument();
  });

  it("says there are none, by who reads it", async () => {
    open({ gates: [] });
    expect(await screen.findByText(/Las crea la administración/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Ver porterías" })).not.toBeInTheDocument();
  });

  it("leads the administration to the gates, and back", async () => {
    const { user, router } = open({ standing: MANAGER, gates: [] });
    expect(await screen.findByText(/Crea la primera/)).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "Ver porterías" }));
    await heading("Porterías");
    expect(router.state.location.pathname).toBe(`/c/${COMMUNITY_ID}/porteria/porterias`);
    await user.click(screen.getByRole("link", { name: "Volver a la puerta" }));
    await heading("Puerta");
  });

  it("lets whoever only reads look, never register", async () => {
    open({ standing: { ...MANAGER, read_only: true }, movements: [movement()] });
    expect(await screen.findByText(/Solo puedes consultar/)).toBeInTheDocument();
    expect(await screen.findByText("Torre 2 · Apto 504")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Escanear/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Residente" })).not.toBeInTheDocument();
  });

  it.each([
    [401, "Tu sesión terminó. Ingresa de nuevo para continuar."],
    [403, "No tienes permiso para operar la portería de este conjunto."],
    [404, "No encontramos este conjunto."],
    [422, "No encontramos este conjunto."],
  ])("explains a %i of the gates", async (status, message) => {
    open();
    refuse("get", GATES, status);
    expect(await alert()).toHaveTextContent(message);
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("says what is loading, and retries when there is no connection", async () => {
    const { user } = open();
    server.use(http.get(GATES, () => HttpResponse.error(), { once: true }));
    expect(await screen.findByText("Cargando la puerta…")).toBeInTheDocument();
    expect(await alert()).toHaveTextContent("No pudimos conectarnos.");
    await user.click(await button("Reintentar"));
    expect(await button(/Escanear código/)).toBeInTheDocument();
  });
});

describe("what happened last", () => {
  it("says each movement in words, with its unit", async () => {
    const kinds: [string, string, string][] = [
      ["entry", "qr", "Entró con código de un día"],
      ["exit", "pass", "Salió con pase temporal"],
      ["entry", "authorized", "Entró autorizado por citófono"],
      ["exit", "household", "Salió un residente"],
      ["package", "package", "Paquete recibido"],
      ["handover", "package", "Paquete entregado"],
      ["entry", "something-new", "Entró"],
    ];
    const { asked } = open({
      movements: kinds.map(([kind, via], n) =>
        movement({ event_id: id(`e${String(n)}`), kind, via }),
      ),
    });
    const region = await screen.findByRole("region", { name: "Lo último aquí" });
    await within(region).findAllByText("Torre 2 · Apto 504");
    const lines = within(region).getAllByRole("listitem");
    lines.forEach((line, n) => {
      expect(line).toHaveTextContent(`Torre 2 · Apto 504${kinds[n]?.[2] ?? "?"}6:31 p. m.`);
    });
    expect(asked[0]).toMatch(/\/gates\/[^/]*d1\/movements\?day=\d{4}-\d\d-\d\d&limit=3$/);
  });

  it("does not invent the name of a unit it does not know", async () => {
    open({ movements: [movement({ unit_id: id("dead") })] });
    expect(await screen.findByText("Unidad sin identificar")).toBeInTheDocument();
  });

  it("says when there is nothing, and does not stop the work when it fails", async () => {
    const { user } = open();
    refuse("get", MOVEMENTS, 500);
    expect(await alert()).toHaveTextContent("No pudimos completar la acción.");
    expect(await button(/Escanear código/)).toBeEnabled();
    server.use(http.get(MOVEMENTS, () => HttpResponse.json([])));
    await user.click(await button("Reintentar"));
    expect(await screen.findByText("Hoy no hay movimientos en esta portería.")).toBeInTheDocument();
  });

  it("finds the visits of a document in every gate", async () => {
    const { user, sent } = open({
      movements: [movement({ gate_name: CARS.name, occurred_at: "2026-12-01T15:00:00Z" })],
    });
    await user.click(await button("Buscar por documento"));
    expect(await heading("Visitas por documento")).toHaveFocus();
    const field = screen.getByLabelText("Documento del visitante");
    await user.type(field, "80.123");
    await user.click(await button("Buscar"));
    expect(await alert()).toHaveTextContent("de 4 a 20 letras o números, sin puntos");
    expect(sent).toEqual([]);
    await user.clear(field);
    await user.type(field, " 80123456 ");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    await user.click(await button("Buscar"));
    const results = await screen.findByRole("region", { name: "Movimientos" });
    expect(results).toHaveTextContent("Entró con código de un día · Portería vehicular");
    expect(results).toHaveTextContent("1 de diciembre");
    expect(sent).toEqual([{ to: "search", body: { document: "80123456" } }]);
    // What is shown is always of the document written.
    await user.type(field, "7");
    expect(screen.queryByRole("region", { name: "Movimientos" })).not.toBeInTheDocument();
    await user.click(await button("Volver a la puerta"));
    await heading("Puerta");
  });

  it("says when a document has no visits, and why a search failed", async () => {
    const { user } = open();
    await user.click(await button("Buscar por documento"));
    const field = await screen.findByLabelText("Documento del visitante");
    await user.type(field, "80123456{Enter}");
    expect(await screen.findByText("No hay visitas con ese documento.")).toBeInTheDocument();
    refuse("post", BY_DOCUMENT, 403);
    await user.type(field, "7{Enter}");
    expect(await alert()).toHaveTextContent("No tienes permiso para operar la portería");
  });
});
