import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  BY_DOCUMENT,
  CARS,
  MOVEMENTS,
  alert,
  button,
  heading,
  id,
  movement,
  open as openAt,
  refuse,
  workingCamera,
} from "../../../tests/door";
import { server } from "../../../tests/server";

vi.mock(import("./camera"), { spy: true });
vi.mock(import("./qrReader"), { spy: true });

beforeEach(() => {
  workingCamera();
  // 7:30 p. m. of the 23rd in Bogotá, already the 24th in UTC.
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-24T00:30:00Z") });
});
afterEach(() => {
  vi.useRealTimers();
});

const open = (options: Parameters<typeof openAt>[0] = {}) =>
  openAt({ at: "porteria/minuta", ...options });
const region = () => screen.findByRole("region", { name: "Movimientos" });
async function lines() {
  const log = await region();
  await waitFor(() => {
    expect(within(log).queryByText("Cargando los movimientos…")).not.toBeInTheDocument();
  });
  return within(log).queryAllByRole("listitem");
}
const dayOf = (url: string | undefined) => new URL(url ?? "").searchParams.get("day");

describe("the log by day", () => {
  it("opens on today and goes back and forth, never past today", async () => {
    const { user, asked } = open({ movements: [movement()] });
    expect(await heading("Minuta")).toHaveFocus();
    expect(await screen.findByText("Hoy, 23 de diciembre")).toBeInTheDocument();
    expect(await lines()).toHaveLength(1);
    expect(screen.queryByText(/^No hay movimientos/)).not.toBeInTheDocument();
    expect(screen.queryByText(/más recientes/)).not.toBeInTheDocument();
    expect(asked[0]).toMatch(/\/gates\/[^/]*d1\/movements\?day=2026-12-23&limit=100$/);
    const after = await button("Día siguiente");
    expect(after).toBeDisabled();
    await user.click(await button("Día anterior"));
    expect(screen.getByText("Ayer, 22 de diciembre")).toBeInTheDocument();
    await user.click(await button("Día anterior"));
    expect(screen.getByText("lunes, 21 de diciembre")).toBeInTheDocument();
    await waitFor(() => {
      expect(dayOf(asked.at(-1))).toBe("2026-12-21");
    });
    await user.click(after);
    await user.click(after);
    expect(screen.getByText("Hoy, 23 de diciembre")).toBeInTheDocument();
    expect(after).toBeDisabled();
  });

  it("filters what is shown", async () => {
    const { user } = open({
      movements: [
        movement({ event_id: id("e1"), kind: "entry" }),
        movement({ event_id: id("e2"), kind: "exit" }),
        movement({ event_id: id("e3"), kind: "package", via: "package" }),
        movement({ event_id: id("e4"), kind: "handover", via: "package" }),
      ],
    });
    expect(await lines()).toHaveLength(4);
    expect(screen.getByRole("radio", { name: "Todo" })).toBeChecked();
    await user.click(screen.getByRole("radio", { name: "Entradas" }));
    expect((await lines()).map((line) => line.textContent)).toEqual([
      expect.stringContaining("Entró"),
    ]);
    await user.click(screen.getByRole("radio", { name: "Salidas" }));
    expect((await lines()).map((line) => line.textContent)).toEqual([
      expect.stringContaining("Salió"),
    ]);
    await user.click(screen.getByRole("radio", { name: "Paquetes" }));
    expect(await lines()).toHaveLength(2);
  });

  it("tells an empty day from a filter with nothing", async () => {
    const { user } = open({ movements: [movement({ kind: "entry" })] });
    expect(await lines()).toHaveLength(1);
    await user.click(screen.getByRole("radio", { name: "Salidas" }));
    expect(screen.getByText("No hay movimientos de ese tipo este día.")).toBeInTheDocument();
    server.use(http.get(MOVEMENTS, () => HttpResponse.json([])));
    await user.click(await button("Día anterior"));
    // Still on "Salidas": the day itself is empty, whatever the filter.
    expect(await screen.findByText("No hay movimientos este día.")).toBeInTheDocument();
  });

  it("says when a day has more than it can show", async () => {
    open({
      movements: Array.from({ length: 100 }, (_, n) => movement({ event_id: id(`9${String(n)}`) })),
    });
    expect(
      await screen.findByText("Solo se muestran los 100 movimientos más recientes de este día."),
    ).toBeInTheDocument();
  });

  it("explains a failure and retries", async () => {
    const { user } = open({ movements: [movement()] });
    server.use(http.get(MOVEMENTS, () => HttpResponse.error(), { once: true }));
    expect(await screen.findByText("Cargando los movimientos…")).toBeInTheDocument();
    expect(await alert()).toHaveTextContent("No pudimos conectarnos.");
    await user.click(await button("Reintentar"));
    expect(await lines()).toHaveLength(1);
  });
});

describe("the log by document", () => {
  it("finds the visits of a document in every gate", async () => {
    const { user, sent } = open({
      movements: [movement({ gate_name: CARS.name, occurred_at: "2026-12-01T15:00:00Z" })],
    });
    await user.click(await screen.findByRole("radio", { name: "Por documento" }));
    expect(screen.getByRole("radio", { name: "Por documento" })).toBeChecked();
    const field = screen.getByLabelText("Documento del visitante");
    await user.type(field, "80.123");
    await user.click(await button("Buscar"));
    expect(await alert()).toHaveTextContent("de 4 a 20 letras o números, sin puntos");
    expect(sent).toEqual([]);
    await user.clear(field);
    await user.type(field, " 80123456 ");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    await user.click(await button("Buscar"));
    const results = await region();
    expect(results).toHaveTextContent("Entró con código de un día · Portería vehicular");
    expect(results).toHaveTextContent("1 de diciembre");
    expect(sent).toEqual([{ to: "search", body: { document: "80123456" } }]);
    // What is shown is always of the document written, and nothing stays when it is left.
    await user.type(field, "7");
    expect(screen.queryByRole("region", { name: "Movimientos" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: "Por día" }));
    await user.click(screen.getByRole("radio", { name: "Por documento" }));
    expect(screen.getByLabelText("Documento del visitante")).toHaveValue("");
  });

  it("says when a document has no visits, and why a search failed", async () => {
    const { user } = open();
    await user.click(await screen.findByRole("radio", { name: "Por documento" }));
    const field = screen.getByLabelText("Documento del visitante");
    await user.type(field, "80123456{Enter}");
    expect(await screen.findByText("No hay visitas con ese documento.")).toBeInTheDocument();
    refuse("post", BY_DOCUMENT, 403);
    await user.type(field, "7{Enter}");
    expect(await alert()).toHaveTextContent("No tienes permiso para operar la portería");
  });
});
