import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { COMMUNITY_ID, STANDING, communityHandlers, unitBody } from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import { replaceSession, setAccessToken } from "../../auth/session";

afterEach(() => {
  vi.restoreAllMocks();
});

const PAGE = `/c/${COMMUNITY_ID}/estado-de-cuenta`;
const MANAGER = { ...STANDING, permissions: ["units.manage" as const] };
const UNIT = unitBody("2", "504", "0.412000");
const OPEN_FEE = {
  id: "00000000-0000-4000-8000-0000000000f1",
  unit_id: UNIT.id,
  kind: "administration_fee",
  reason: "Noviembre de 2026",
  incurred_on: "2026-11-01",
  valid_from: "2026-11-02T15:00:00Z",
  valid_until: null,
  opened_by: "00000000-0000-4000-8000-000000000001",
  opened_by_name: "Laura Pérez",
  opened_by_platform: false,
  closed_by: null,
  closed_by_name: null,
  closed_by_platform: false,
};
const CLOSED_FINE = {
  ...OPEN_FEE,
  id: "00000000-0000-4000-8000-0000000000f2",
  kind: "fine",
  reason: "Ruido después de las 10 p. m.",
  incurred_on: "2026-10-14",
  valid_until: "2026-10-20T15:00:00Z",
  closed_by: "00000000-0000-4000-8000-000000000001",
};

const ACCOUNT = "00000000-0000-4000-8000-00000000a001";
const OTHER = "00000000-0000-4000-8000-00000000a002";

/** A token shaped like the backend's JWT: only the `sub` claim matters to the client. */
function tokenOf(account: string): string {
  return `h.${btoa(JSON.stringify({ sub: account })).replaceAll("=", "")}.s`;
}

/** Runs `change` while the next upload's file is being hashed, before the request leaves. */
function whileHashing(change: () => void): void {
  const digest = crypto.subtle.digest.bind(crypto.subtle);
  vi.spyOn(crypto.subtle, "digest").mockImplementationOnce(async (algorithm, data) => {
    change();
    return digest(algorithm, data);
  });
}

function open(items: unknown[] = [], units: unknown[] = [UNIT]) {
  setAccessToken(tokenOf(ACCOUNT));
  server.use(
    ...communityHandlers(MANAGER),
    http.get("*/api/communities/:id/units", () => HttpResponse.json(units)),
    http.get("*/api/communities/:id/account-status/units/:unit/items", () =>
      HttpResponse.json(items),
    ),
  );
  return renderAt(PAGE);
}

async function lookUp(tower = "2", number = "504") {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Torre"), tower);
  await user.type(screen.getByLabelText("Número"), number);
  await user.click(screen.getByRole("button", { name: "Ver estado" }));
  return user;
}

// Each card takes its own columns: opening has five, closing has three.
const OPEN_CSV = "tower,number,kind,reason,incurred_on\n2,504,fine,Ruido,2026-12-01\n";
const CLOSE_CSV = "tower,number,kind\n2,504,fine\n";

async function sendFile(card: string, button: string) {
  const user = userEvent.setup();
  const section = await screen.findByRole("region", { name: card });
  const content = card.startsWith("Cerrar") ? CLOSE_CSV : OPEN_CSV;
  await user.upload(
    within(section).getByLabelText("Archivo CSV"),
    new File([content], "pendientes.csv", { type: "" }),
  );
  await within(section).findByText(/Listo para enviar/);
  await user.click(within(section).getByRole("button", { name: button }));
  return { user, section };
}

describe("account status screen", () => {
  it("looks a unit up by tower and number and tells it has outstanding items", async () => {
    open([OPEN_FEE, CLOSED_FINE]);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Estado de cuenta" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    await lookUp();
    expect(await screen.findByRole("heading", { name: "Torre 2, apto 504" })).toBeInTheDocument();
    expect(screen.getByText("Con pendientes")).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Pendientes de la unidad" });
    expect(within(table).getByText("Cuota de administración")).toBeInTheDocument();
    expect(within(table).getByText("Noviembre de 2026")).toBeInTheDocument();
    expect(within(table).getByText("1 nov 2026")).toBeInTheDocument();
    expect(within(table).getByText("Abierto")).toBeInTheDocument();
    expect(within(table).getByText(/Cerrado el 20 oct 2026/)).toBeInTheDocument();
    expect(within(table).getAllByRole("button", { name: /^Cerrar pendiente:/ })).toHaveLength(1);
  });

  it("opens an item's detail with who recorded it and who closed it", async () => {
    open([OPEN_FEE, { ...CLOSED_FINE, opened_by_platform: true, opened_by_name: null }]);
    const user = await lookUp();
    const opener = await screen.findByRole("button", {
      name: "Detalle del pendiente: Noviembre de 2026",
    });
    await user.click(opener);
    let card = within(screen.getByRole("dialog", { name: "Cuota de administración" }));
    expect(card.getByText("Torre 2, apto 504")).toBeInTheDocument();
    expect(card.getByText("Abierto")).toBeInTheDocument();
    expect(card.getByText(/^2 nov 2026, 10:00\sa\.\sm\.$/)).toBeInTheDocument();
    expect(card.getByText("Por Laura Pérez")).toBeInTheDocument();
    expect(card.queryByText("Cerrado")).not.toBeInTheDocument();
    await user.click(card.getByRole("button", { name: "Volver" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(opener).toHaveFocus();

    await user.click(screen.getByRole("button", { name: /^Detalle del pendiente: Ruido/ }));
    card = within(screen.getByRole("dialog", { name: "Multa" }));
    expect(card.getByText("Por la administración de la plataforma")).toBeInTheDocument();
    // Its account has no person in the community any more to take a name from.
    expect(card.getByText("Por alguien de la administración")).toBeInTheDocument();
    expect(card.getByText(/^20 oct 2026, 10:00\sa\.\sm\.$/)).toBeInTheDocument();
  });

  it("matches the tower and number without caring about case or edge spaces", async () => {
    open([], [unitBody("A", "12B", "1.000000")]);
    await lookUp(" a ", "12b ");
    expect(await screen.findByRole("heading", { name: "Torre A, apto 12B" })).toBeInTheDocument();
  });

  it("finds a unit that belongs to no tower, leaving the tower empty", async () => {
    open([], [unitBody("", "5", "1.000000")]);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Ver estado" }));
    expect(await screen.findByText("Escribe el número de la unidad.")).toBeVisible();
    expect(screen.getByLabelText("Número")).toHaveFocus();
    await user.type(screen.getByLabelText("Número"), "5");
    await user.click(screen.getByRole("button", { name: "Ver estado" }));
    expect(await screen.findByRole("heading", { name: "Unidad 5" })).toBeInTheDocument();
  });

  it("says a house number that does not exist when no tower was typed", async () => {
    open([], [unitBody("", "5", "1.000000")]);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Número"), "9");
    await user.click(screen.getByRole("button", { name: "Ver estado" }));
    expect(await screen.findByText(/No encontramos la unidad 9/)).toBeVisible();
  });

  it("prefers the unit typed exactly when two differ only in case", async () => {
    open([], [unitBody("A", "1", "0.500000"), unitBody("a", "1", "0.500000")]);
    await lookUp("a", "1");
    expect(await screen.findByRole("heading", { name: "Torre a, apto 1" })).toBeInTheDocument();
  });

  it("says the unit is up to date when nothing is open", async () => {
    open([CLOSED_FINE]);
    await lookUp();
    expect(await screen.findByText("Al día")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Cerrar pendiente:/ })).not.toBeInTheDocument();
  });

  it("says so when the unit has no items at all", async () => {
    open([]);
    await lookUp();
    expect(await screen.findByText(/no tiene pendientes registrados/)).toBeInTheDocument();
    expect(screen.getByText("Al día")).toBeInTheDocument();
  });

  it("asks for the number, and says when the unit does not exist", async () => {
    open();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Ver estado" }));
    expect(await screen.findByText("Escribe el número de la unidad.")).toBeVisible();
    expect(screen.getByLabelText("Número")).toHaveFocus();
    await user.type(screen.getByLabelText("Torre"), "9");
    expect(screen.queryByText(/Escribe el número/)).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("Número"), "999");
    await user.click(screen.getByRole("button", { name: "Ver estado" }));
    expect(await screen.findByText(/No encontramos la torre 9, apto 999/)).toBeVisible();
  });

  it("points to the units section when the community has no units", async () => {
    open([], []);
    expect(await screen.findByText(/todavía no tiene unidades/)).toBeVisible();
  });

  it("closes an item and reads the list again", async () => {
    let closed = false;
    open([OPEN_FEE]);
    server.use(
      http.get("*/api/communities/:id/account-status/units/:unit/items", () =>
        HttpResponse.json(
          closed ? [{ ...OPEN_FEE, valid_until: "2026-12-12T15:00:00Z" }] : [OPEN_FEE],
        ),
      ),
      http.post("*/api/communities/:id/account-status/items/:item/close", () => {
        closed = true;
        return HttpResponse.json({ ...OPEN_FEE, valid_until: "2026-12-12T15:00:00Z" });
      }),
    );
    const user = await lookUp();
    await user.click(
      await screen.findByRole("button", { name: "Cerrar pendiente: Noviembre de 2026" }),
    );
    expect(await screen.findByText("Pendiente cerrado.")).toBeVisible();
    expect(await screen.findByText("Al día")).toBeVisible();
  });

  it("explains a 409 on close (already closed) and shows the list as it is now", async () => {
    open([OPEN_FEE]);
    server.use(
      http.post("*/api/communities/:id/account-status/items/:item/close", () =>
        HttpResponse.json({ detail: "already closed" }, { status: 409 }),
      ),
    );
    const user = await lookUp();
    await user.click(await screen.findByRole("button", { name: /^Cerrar pendiente:/ }));
    expect(await screen.findByText(/ya estaba cerrado/)).toBeVisible();
  });

  it("registers an item with its kind, reason and date, and clears the form", async () => {
    let body: unknown = null;
    open([]);
    server.use(
      http.post("*/api/communities/:id/account-status/units/:unit/items", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(OPEN_FEE, { status: 201 });
      }),
    );
    const user = await lookUp();
    await user.click(await screen.findByRole("radio", { name: "Multa" }));
    await user.type(screen.getByLabelText(/^Motivo/), "  Ruido  ");
    await user.type(screen.getByLabelText(/Fecha en que se causó/), "2026-12-01");
    await user.click(screen.getByRole("button", { name: "Registrar pendiente" }));
    expect(await screen.findByText("Pendiente registrado.")).toBeVisible();
    expect(body).toEqual({ kind: "fine", reason: "Ruido", incurred_on: "2026-12-01" });
    expect(screen.getByLabelText(/^Motivo/)).toHaveValue("");
  });

  it("sends no date when it is left empty (the backend means today)", async () => {
    let body: unknown = null;
    open([]);
    server.use(
      http.post("*/api/communities/:id/account-status/units/:unit/items", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(OPEN_FEE, { status: 201 });
      }),
    );
    const user = await lookUp();
    await user.type(await screen.findByLabelText(/^Motivo/), "Diciembre");
    await user.click(screen.getByRole("button", { name: "Registrar pendiente" }));
    await screen.findByText("Pendiente registrado.");
    expect(body).toEqual({ kind: "administration_fee", reason: "Diciembre", incurred_on: null });
  });

  it("holds the form still while a registration is in flight, so it is never sent twice", async () => {
    let calls = 0;
    const held = Promise.withResolvers<void>();
    open([]);
    server.use(
      http.post("*/api/communities/:id/account-status/units/:unit/items", async () => {
        calls += 1;
        await held.promise;
        return HttpResponse.json(OPEN_FEE, { status: 201 });
      }),
    );
    const user = await lookUp();
    const reason = await screen.findByLabelText(/^Motivo/);
    await user.type(reason, "Cuota");
    await user.click(screen.getByRole("button", { name: "Registrar pendiente" }));
    await waitFor(() => expect(calls).toBe(1));
    expect(reason).toHaveAttribute("readonly");
    expect(screen.getByRole("radio", { name: "Multa" })).toBeDisabled();
    await user.type(reason, " ");
    await user.click(screen.getByRole("button", { name: /Registrando|Registrar pendiente/ }));
    expect(reason).toHaveValue("Cuota");
    held.resolve();
    expect(await screen.findByText("Pendiente registrado.")).toBeVisible();
    expect(calls).toBe(1);
  });

  it("asks for the reason before sending anything", async () => {
    let asked = false;
    open([]);
    server.use(
      http.post("*/api/communities/:id/account-status/units/:unit/items", () => {
        asked = true;
        return HttpResponse.json(OPEN_FEE, { status: 201 });
      }),
    );
    const user = await lookUp();
    await user.click(await screen.findByRole("button", { name: "Registrar pendiente" }));
    expect(await screen.findByText("Escribe el motivo del pendiente.")).toBeVisible();
    expect(screen.getByLabelText(/^Motivo/)).toHaveFocus();
    expect(asked).toBe(false);
  });

  it.each([
    [422, "Revisa el motivo y la fecha"],
    [403, "No tienes permiso para cambiar"],
    [404, "No encontramos la unidad"],
  ])("answers a %s when registering in Spanish", async (status, text) => {
    open([]);
    server.use(
      http.post("*/api/communities/:id/account-status/units/:unit/items", () =>
        HttpResponse.json({ detail: "English text" }, { status }),
      ),
    );
    const user = await lookUp();
    await user.type(await screen.findByLabelText(/^Motivo/), "Algo");
    await user.click(screen.getByRole("button", { name: "Registrar pendiente" }));
    expect(await screen.findByText(new RegExp(text))).toBeVisible();
    expect(screen.queryByText(/English text/)).not.toBeInTheDocument();
  });

  it("opens many items from a CSV and reads the lists again", async () => {
    open([]);
    server.use(
      http.post("*/api/communities/:id/account-status/items", () =>
        HttpResponse.json({ items_opened: 31 }, { status: 201 }),
      ),
    );
    const { section } = await sendFile("Cargar pendientes (CSV)", "Cargar pendientes");
    expect(await within(section).findByText(/31 pendientes registrados/)).toBeVisible();
  });

  it("lists the refused rows of a CSV with their line, the backend's text marked as technical", async () => {
    open([]);
    server.use(
      http.post("*/api/communities/:id/account-status/items", () =>
        HttpResponse.json(
          {
            detail: {
              message: "bad rows",
              errors: [{ line: 3, message: "unknown unit" }],
              truncated: true,
            },
          },
          { status: 422 },
        ),
      ),
    );
    const { section } = await sendFile("Cargar pendientes (CSV)", "Cargar pendientes");
    expect(await within(section).findByText(/No se cambió nada/)).toBeVisible();
    expect(within(section).getByText("Línea 3")).toBeVisible();
    expect(within(section).getByText("unknown unit")).toHaveAttribute("lang", "en");
    expect(within(section).getByText(/Hay más errores/)).toBeVisible();
  });

  it("closes many items from a CSV and lists the units that had nothing open", async () => {
    let body: string | null = null;
    open([]);
    server.use(
      http.post("*/api/communities/:id/account-status/items/close", async ({ request }) => {
        body = await request.text();
        return HttpResponse.json({
          items_closed: 1,
          skipped: [{ line: 2, reason: "nothing open" }],
        });
      }),
    );
    const { section } = await sendFile("Cerrar pendientes (CSV)", "Cerrar pendientes");
    await within(section).findByText(/1 pendiente cerrado\./);
    expect(body).toBe(CLOSE_CSV);
    expect(await within(section).findByText(/1 pendiente cerrado\./)).toBeVisible();
    expect(within(section).getByText(/1 fila omitida/)).toBeVisible();
    expect(within(section).getByText("nothing open")).toHaveAttribute("lang", "en");
  });

  it("sends the file as it is, with one idempotency key, and lets it go once applied", async () => {
    const seen: { type: string | null; key: string | null; body: string | null; calls: number } = {
      type: null,
      key: null,
      body: null,
      calls: 0,
    };
    open([]);
    server.use(
      http.post("*/api/communities/:id/account-status/items", async ({ request }) => {
        seen.type = request.headers.get("content-type");
        seen.key = request.headers.get("idempotency-key");
        seen.body = await request.text();
        seen.calls += 1;
        return HttpResponse.json({ items_opened: 2 }, { status: 201 });
      }),
    );
    const { user, section } = await sendFile("Cargar pendientes (CSV)", "Cargar pendientes");
    await within(section).findByText(/2 pendientes registrados/);
    expect(seen.type).toBe("text/csv");
    // The bytes of the picked file, not an empty or transformed body.
    expect(seen.body).toBe(OPEN_CSV);
    expect(seen.key).toMatch(/^[A-Za-z0-9_-]{1,64}$/);
    // The same file cannot be sent twice by a second click: a new pick is needed.
    await user.click(within(section).getByRole("button", { name: "Cargar pendientes" }));
    expect(await within(section).findByText(/Elige un archivo CSV/)).toBeVisible();
    expect(seen.calls).toBe(1);
  });

  it("asks for a file before sending, and refuses to send nothing", async () => {
    open([]);
    const user = userEvent.setup();
    const section = await screen.findByRole("region", { name: "Cargar pendientes (CSV)" });
    await user.click(within(section).getByRole("button", { name: "Cargar pendientes" }));
    expect(await within(section).findByText(/Elige un archivo CSV/)).toBeVisible();
    expect(within(section).getByRole("button", { name: /Arrastra el archivo/ })).toHaveFocus();
  });

  it.each([
    [401, "Tu sesión terminó"],
    [403, "No tienes permiso para cambiar"],
    [404, "No encontramos la unidad o el pendiente"],
    [408, "tardó demasiado"],
    [409, "Otra carga está en curso"],
    [413, "demasiado grande"],
    [415, "no es un CSV"],
    [400, "no se pudo leer"],
    [422, "no se pudo leer"],
    [500, "No pudimos completar"],
  ])("answers a %s on a file in Spanish", async (status, text) => {
    open([]);
    server.use(
      http.post("*/api/communities/:id/account-status/items", () =>
        HttpResponse.json({ detail: "x" }, { status }),
      ),
    );
    const { section } = await sendFile("Cargar pendientes (CSV)", "Cargar pendientes");
    expect(await within(section).findByText(new RegExp(text))).toBeVisible();
  });

  it("sends a file's 401 to sign in", async () => {
    open([]);
    server.use(
      http.post("*/api/communities/:id/account-status/items", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    const { section } = await sendFile("Cargar pendientes (CSV)", "Cargar pendientes");
    expect(await within(section).findByRole("link", { name: "Ingresar" })).toBeVisible();
  });

  it("says the server could not be reached", async () => {
    open([]);
    server.use(http.post("*/api/communities/:id/account-status/items", () => HttpResponse.error()));
    const { section } = await sendFile("Cargar pendientes (CSV)", "Cargar pendientes");
    expect(await within(section).findByText(/No pudimos conectar/)).toBeVisible();
  });

  it.each([
    ["Cargar pendientes (CSV)", "Cargar pendientes", "items"],
    ["Cerrar pendientes (CSV)", "Cerrar pendientes", "items/close"],
  ])(
    "%s: after a lost answer and a reload, the same file goes with the same key",
    async (card, button, path) => {
      const keys: (string | null)[] = [];
      let lose = true;
      open([]);
      server.use(
        http.post(`*/api/communities/:id/account-status/${path}`, ({ request }) => {
          keys.push(request.headers.get("idempotency-key"));
          if (lose) {
            return HttpResponse.error();
          }
          return path === "items"
            ? HttpResponse.json({ items_opened: 1 }, { status: 201 })
            : HttpResponse.json({ items_closed: 1, skipped: [] });
        }),
      );
      const first = await sendFile(card, button);
      expect(await within(first.section).findByText(/No pudimos conectar/)).toBeVisible();

      cleanup(); // the page reloads: nothing in memory survives
      lose = false;
      open([]);
      const second = await sendFile(card, button);
      expect(
        await within(second.section).findByText(/1 pendiente (registrado|cerrado)/),
      ).toBeVisible();

      // The answer arrived, so the same file picked again is a new operation.
      await sendFile(card, button);
      await waitFor(() => expect(keys).toHaveLength(3));
      expect(keys[0]).toMatch(/^[A-Za-z0-9_-]{1,64}$/);
      expect(keys[1]).toBe(keys[0]);
      expect(keys[2]).not.toBe(keys[0]);
    },
  );

  it.each([400, 413, 415, 422])(
    "lets the key go on a %s, since a refused file records nothing",
    async (status) => {
      const keys: (string | null)[] = [];
      open([]);
      server.use(
        http.post("*/api/communities/:id/account-status/items", ({ request }) => {
          keys.push(request.headers.get("idempotency-key"));
          return HttpResponse.json({ detail: "x" }, { status });
        }),
      );
      await sendFile("Cargar pendientes (CSV)", "Cargar pendientes");
      await waitFor(() => expect(keys).toHaveLength(1));
      await sendFile("Cargar pendientes (CSV)", "Cargar pendientes");
      await waitFor(() => expect(keys).toHaveLength(2));
      expect(keys[1]).not.toBe(keys[0]);
    },
  );

  it.each([401, 403, 404, 408, 409, 429, 500, 503])(
    "keeps the key on a %s, which says nothing about an earlier attempt",
    async (status) => {
      const keys: (string | null)[] = [];
      open([]);
      server.use(
        http.post("*/api/communities/:id/account-status/items", ({ request }) => {
          keys.push(request.headers.get("idempotency-key"));
          return HttpResponse.json({ detail: "x" }, { status });
        }),
      );
      const { section } = await sendFile("Cargar pendientes (CSV)", "Cargar pendientes");
      await waitFor(() => expect(keys).toHaveLength(1));
      // The first send has settled (its button is no longer "Enviando…").
      await within(section).findByRole("button", { name: "Cargar pendientes" });
      // A 401 ends the session; the same person signing in again finds the same key.
      replaceSession(tokenOf(ACCOUNT));
      await sendFile("Cargar pendientes (CSV)", "Cargar pendientes");
      await waitFor(() => expect(keys).toHaveLength(2));
      expect(keys[0]).toMatch(/^[A-Za-z0-9_-]{1,64}$/);
      expect(keys[1]).toBe(keys[0]);
    },
  );

  it.each([
    ["another person signs in", () => replaceSession(tokenOf(OTHER))],
    ["the person signs out", () => replaceSession(null)],
    ["the token turns into another account's", () => setAccessToken(tokenOf(OTHER))],
  ])("never sends an upload when, while the file is read, %s", async (_, change) => {
    let calls = 0;
    open([]);
    server.use(
      http.post("*/api/communities/:id/account-status/items", () => {
        calls += 1;
        return HttpResponse.json({ items_opened: 1 }, { status: 201 });
      }),
    );
    whileHashing(change);
    const { section } = await sendFile("Cargar pendientes (CSV)", "Cargar pendientes");
    expect(await within(section).findByRole("link", { name: "Ingresar" })).toBeVisible();
    expect(within(section).getByText(/Tu sesión terminó/)).toBeVisible();
    expect(calls).toBe(0);
  });

  it("waits for a renewal another request started, then sends as the same person", async () => {
    const auth: (string | null)[] = [];
    open([]);
    server.use(
      http.post("*/api/communities/:id/account-status/items", ({ request }) => {
        auth.push(request.headers.get("authorization"));
        return HttpResponse.json({ items_opened: 1 }, { status: 201 });
      }),
    );
    const renewed = tokenOf(ACCOUNT);
    whileHashing(() => {
      setAccessToken(null); // another request's 401 dropped the token and is renewing it
      setTimeout(() => setAccessToken(renewed), 20);
    });
    const { section } = await sendFile("Cargar pendientes (CSV)", "Cargar pendientes");
    expect(await within(section).findByText(/1 pendiente registrado/)).toBeVisible();
    expect(auth).toEqual([`Bearer ${renewed}`]);
  });

  it("a send that took the key while another was in flight still replays after it", async () => {
    const keys: (string | null)[] = [];
    let first = true;
    const firstAnswer = Promise.withResolvers<void>();
    open([]);
    server.use(
      http.post("*/api/communities/:id/account-status/items", async ({ request }) => {
        keys.push(request.headers.get("idempotency-key"));
        if (first) {
          first = false;
          // The first upload is slow; the screen is left and opened again meanwhile.
          await firstAnswer.promise;
          return HttpResponse.json({ items_opened: 1 }, { status: 201 });
        }
        return keys.length === 2
          ? HttpResponse.json({ detail: "x" }, { status: 409 }) // still running
          : HttpResponse.json({ items_opened: 1 }, { status: 201 }); // the replay
      }),
    );
    await sendFile("Cargar pendientes (CSV)", "Cargar pendientes");
    await waitFor(() => expect(keys).toHaveLength(1));
    cleanup(); // the screen is left; the first request goes on
    open([]);
    const again = await sendFile("Cargar pendientes (CSV)", "Cargar pendientes");
    await within(again.section).findByText(/Otra carga está en curso/);
    // The first one is applied now, on a screen nobody sees; its answer reaches `forget`, which
    // reads the key's slot before deciding.
    const reads = vi.spyOn(Storage.prototype, "getItem");
    const slotReads = () =>
      reads.mock.calls.filter(([name]) => name.startsWith("mi-conjunto:csv-key:")).length;
    firstAnswer.resolve();
    await waitFor(() => expect(slotReads()).toBe(1));
    await sendFile("Cargar pendientes (CSV)", "Cargar pendientes");
    await waitFor(() => expect(keys).toHaveLength(3));
    expect(new Set(keys).size).toBe(1); // one operation: the third send replays the first
  });

  it.each([
    [401, "Tu sesión terminó"],
    [403, "No tienes permiso para ver el estado de cuenta"],
    [404, "No encontramos este conjunto"],
    [500, "No pudimos cargar las unidades"],
  ])("answers a %s on the unit list", async (status, text) => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers(MANAGER),
      http.get("*/api/communities/:id/units", () => HttpResponse.json({ detail: "x" }, { status })),
    );
    renderAt(PAGE);
    expect(await screen.findByText(new RegExp(text))).toBeVisible();
  });

  it("offers to sign in after a 401 on the unit list", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers(MANAGER),
      http.get("*/api/communities/:id/units", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    renderAt(PAGE);
    expect(await screen.findByRole("link", { name: "Ingresar" })).toBeVisible();
  });

  it("offers a retry after a 500 on the unit list and loads again", async () => {
    setAccessToken("token-1");
    let status = 500;
    server.use(
      ...communityHandlers(MANAGER),
      http.get("*/api/communities/:id/units", () => HttpResponse.json({ detail: "x" }, { status })),
    );
    renderAt(PAGE);
    const retry = await screen.findByRole("button", { name: "Reintentar" });
    status = 200;
    server.use(http.get("*/api/communities/:id/units", () => HttpResponse.json([UNIT])));
    await userEvent.setup().click(retry);
    expect(await screen.findByRole("button", { name: "Ver estado" })).toBeVisible();
  });

  it("offers no retry after a 403 on the unit list", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers(MANAGER),
      http.get("*/api/communities/:id/units", () =>
        HttpResponse.json({ detail: "x" }, { status: 403 }),
      ),
    );
    renderAt(PAGE);
    await screen.findByText(/No tienes permiso/);
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("offers no retry when the unit's items answer 403", async () => {
    open([]);
    server.use(
      http.get("*/api/communities/:id/account-status/units/:unit/items", () =>
        HttpResponse.json({ detail: "x" }, { status: 403 }),
      ),
    );
    await lookUp();
    expect(await screen.findByText(/No tienes permiso para ver el estado de cuenta/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("offers to sign in after a 401 on the unit's items, with no retry", async () => {
    open([]);
    server.use(
      http.get("*/api/communities/:id/account-status/units/:unit/items", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    await lookUp();
    expect(await screen.findByText(/Tu sesión terminó/)).toBeVisible();
    expect(screen.getByRole("link", { name: "Ingresar" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("says the unit was not found after a 404 on its items, with no retry", async () => {
    open([]);
    server.use(
      http.get("*/api/communities/:id/account-status/units/:unit/items", () =>
        HttpResponse.json({ detail: "x" }, { status: 404 }),
      ),
    );
    await lookUp();
    expect(await screen.findByText(/No encontramos esta unidad/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("does not send a registration twice when the reason is edited while it is on its way", async () => {
    let calls = 0;
    open([]);
    server.use(
      http.post("*/api/communities/:id/account-status/units/:unit/items", async () => {
        calls += 1;
        await new Promise((resolve) => setTimeout(resolve, 150));
        return HttpResponse.json(OPEN_FEE, { status: 201 });
      }),
    );
    const user = await lookUp();
    await user.type(await screen.findByLabelText(/^Motivo/), "Diciembre");
    await user.click(screen.getByRole("button", { name: "Registrar pendiente" }));
    // Typing while it is pending must not make the button look idle again.
    await user.type(screen.getByLabelText(/^Motivo/), "x");
    expect(screen.getByRole("button", { name: "Registrando…" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
    await user.click(screen.getByRole("button", { name: "Registrando…" }));
    await screen.findByText("Pendiente registrado.");
    expect(calls).toBe(1);
  });

  it("offers a retry when the unit's items fail to load", async () => {
    open([]);
    server.use(
      http.get("*/api/communities/:id/account-status/units/:unit/items", () =>
        HttpResponse.json({ detail: "x" }, { status: 500 }),
      ),
    );
    await lookUp();
    expect(await screen.findByText(/No pudimos cargar los pendientes/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Reintentar" })).toBeVisible();
  });

  it("says loading with a status while the units are on their way", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers(MANAGER),
      http.get("*/api/communities/:id/units", async () => {
        await new Promise((resolve) => setTimeout(resolve, 50));
        return HttpResponse.json([UNIT]);
      }),
    );
    renderAt(PAGE);
    expect(await screen.findByText("Cargando las unidades…")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByText("Cargando las unidades…")).not.toBeInTheDocument(),
    );
  });
});
