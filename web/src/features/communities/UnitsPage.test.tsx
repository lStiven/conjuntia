import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { MyStanding } from "../../api/generated/model";
import {
  COMMUNITY_ID,
  OTHER_COMMUNITY_ID,
  STANDING,
  communityHandlers,
} from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import { setAccessToken } from "../../auth/session";

const PAGE = `/c/${COMMUNITY_ID}/unidades`;
const MANAGER = { ...STANDING, permissions: ["units.manage" as const] };
const CONFIGURER = {
  ...STANDING,
  permissions: ["units.manage" as const, "community.configure" as const],
};

function unit(tower: string, number: string, coefficient: string) {
  return {
    id: `00000000-0000-4000-8000-${tower}${number}`.padEnd(36, "0"),
    tower,
    number,
    coefficient,
    created_at: "2026-02-01T00:00:00Z",
  };
}

const RULES = {
  unit_with_outstanding_items_may_vote: false,
  max_proxies_per_person: 2,
  min_notice_days: 15,
  temporary_pass_days: 1,
  tenant_may_enter_lottery: false,
  max_people_per_tenant: 4,
  max_tenants_per_unit: 2,
  lottery_frequency: "yearly",
  coefficient_tolerance: "0.050",
  max_active_visitor_qr_per_unit: 10,
  max_active_passes_per_unit: 3,
  outstanding_items_deadline_days: 1,
  assembly_entry_limit_minutes: 0,
};

function open(standing: MyStanding = MANAGER, units: unknown[] = []) {
  setAccessToken("token-1");
  server.use(
    ...communityHandlers(standing),
    http.get("*/api/communities/:id/units", () => HttpResponse.json(units)),
    http.get("*/api/communities/:id/rules", () => HttpResponse.json(RULES)),
  );
  return renderAt(PAGE);
}

const csv = () =>
  new File(["tower,number,coefficient\n1,101,0.400000\n"], "unidades.csv", {
    type: "application/vnd.ms-excel",
  });

async function pickAndSubmit(file = csv()) {
  const user = userEvent.setup();
  await user.upload(await screen.findByLabelText("Archivo CSV"), file);
  await screen.findByText(/Listo para enviar/);
  await user.click(screen.getByRole("button", { name: "Cargar unidades" }));
  return user;
}

describe("units screen", () => {
  it("lists the units with the decimal comma and the exact total", async () => {
    open(MANAGER, [unit("1", "101", "0.398500"), unit("2", "504", "0.412000")]);
    expect(await screen.findByRole("heading", { level: 1, name: "Unidades" })).toBeInTheDocument();
    const table = await screen.findByRole("table", { name: "Unidades del conjunto" });
    expect(within(table).getByText("0,412000 %")).toBeInTheDocument();
    // Each unit opens its people and coefficient screen (1.2).
    expect(
      within(table).getByRole("link", { name: "Ver la unidad: torre 2, apto 504" }),
    ).toHaveAttribute("href", expect.stringMatching(new RegExp(`^/c/${COMMUNITY_ID}/unidades/`)));
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(screen.getByText("0,810500")).toBeInTheDocument();
    expect(screen.getByText("2 unidades")).toBeInTheDocument();
    expect(screen.getByText(/2 unidades cargadas\./)).toBeInTheDocument();
    // The menu's "Inicio" is the way back: no second link with another name.
    expect(screen.queryByRole("link", { name: "Inicio del conjunto" })).not.toBeInTheDocument();
  });

  it("does not read the rules, nor judge the tolerance, without the permission", async () => {
    let rulesAsked = false;
    open(MANAGER, [unit("1", "101", "96.420000")]);
    server.use(
      http.get("*/api/communities/:id/rules", () => {
        rulesAsked = true;
        return HttpResponse.json(RULES);
      }),
    );
    expect(await screen.findByText("96,420000")).toBeInTheDocument();
    expect(screen.queryByText(/Tolerancia del conjunto/)).not.toBeInTheDocument();
    expect(screen.queryByText(/tolerancia\./)).not.toBeInTheDocument();
    expect(rulesAsked).toBe(false);
  });

  it("says the total is outside the tolerance, with the gap, when the rules can be read", async () => {
    open(CONFIGURER, [unit("1", "101", "96.420000")]);
    expect(await screen.findByText(/Fuera de la tolerancia/)).toBeInTheDocument();
    expect(screen.getByText(/Faltan 3,580000 % para llegar a 100 %/)).toBeInTheDocument();
    expect(
      screen.getByText("Tolerancia del conjunto: ±0,050 %", { exact: false }),
    ).toBeInTheDocument();
  });

  it("says the total is within the tolerance", async () => {
    open(CONFIGURER, [unit("1", "101", "99.980000")]);
    expect(await screen.findByText(/Dentro de la tolerancia/)).toBeInTheDocument();
    expect(screen.getByText(/Faltan 0,020000 %/)).toBeInTheDocument();
  });

  it("names a total above 100 % as such", async () => {
    open(CONFIGURER, [unit("1", "101", "100.040000")]);
    expect(await screen.findByText(/Sobran 0,040000 %/)).toBeInTheDocument();
  });

  it("shows no gap when the total is exactly 100 %", async () => {
    open(CONFIGURER, [unit("1", "101", "100.000000")]);
    expect(await screen.findByText(/Dentro de la tolerancia/)).toBeInTheDocument();
    expect(screen.queryByText(/Faltan|Sobran/)).not.toBeInTheDocument();
  });

  it("invites to load the first file when there are no units", async () => {
    open();
    expect(await screen.findByText(/Todavía no hay unidades/)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.getByText("0 unidades")).toBeInTheDocument();
  });

  it("says loading while the list is on its way", async () => {
    open();
    server.use(
      http.get("*/api/communities/:id/units", async () => {
        await new Promise((resolve) => setTimeout(resolve, 50));
        return HttpResponse.json([]);
      }),
    );
    expect(await screen.findByText("Cargando las unidades…")).toBeInTheDocument();
    expect(await screen.findByText(/Todavía no hay unidades/)).toBeInTheDocument();
  });

  it("offers to retry when the list fails, and recovers", async () => {
    open();
    let calls = 0;
    server.use(
      http.get("*/api/communities/:id/units", () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ detail: "boom" }, { status: 500 })
          : HttpResponse.json([unit("1", "101", "0.5")]);
      }),
    );
    const user = userEvent.setup();
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos cargar las unidades");
    await user.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("table")).toBeInTheDocument();
  });

  it.each([
    [403, "No tienes permiso para ver las unidades"],
    [404, "No encontramos este conjunto"],
    [422, "No encontramos este conjunto"],
  ])("shows a %i as its own message, with nothing to retry", async (status, message) => {
    open();
    server.use(
      http.get("*/api/communities/:id/units", () => HttpResponse.json({ detail: "x" }, { status })),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("says the session ended on a 401 the renewal could not fix, with the way to sign in", async () => {
    open();
    server.use(
      http.get("*/api/communities/:id/units", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("Tu sesión terminó");
    expect(screen.getByRole("link", { name: "Ingresar" })).toHaveAttribute("href", "/ingresar");
  });
});

describe("units screen: states and accessibility", () => {
  it("titles the page and puts focus on its heading", async () => {
    open();
    const heading = await screen.findByRole("heading", { level: 1, name: "Unidades" });
    expect(heading).toHaveFocus();
    expect(document.title).toBe("Unidades · Mi Conjunto");
  });

  it("makes the list a labelled, keyboard-scrollable region", async () => {
    open(MANAGER, [unit("1", "101", "0.400000")]);
    const region = await screen.findByRole("region", { name: "Lista de unidades" });
    expect(region).toHaveAttribute("tabindex", "0");
  });

  it("says one unit in the singular", async () => {
    open(MANAGER, [unit("1", "101", "0.400000")]);
    expect(await screen.findByText(/1 unidad cargada\./)).toBeInTheDocument();
  });

  it("gives an empty community no verdict, only the invitation to load a file", async () => {
    open(CONFIGURER, []);
    expect(await screen.findByText(/Todavía no hay unidades/)).toBeInTheDocument();
    expect(screen.queryByText(/Fuera de la tolerancia|Faltan/)).not.toBeInTheDocument();
    expect(screen.queryByText("Total cargado")).not.toBeInTheDocument();
  });

  it("says when a coefficient cannot be read, instead of hiding the total silently", async () => {
    open(MANAGER, [unit("1", "101", "oops")]);
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos calcular el total");
    expect(screen.getByRole("table")).toBeInTheDocument();
  });

  it("hides the upload when the list answers 403", async () => {
    open();
    server.use(
      http.get("*/api/communities/:id/units", () =>
        HttpResponse.json({ detail: "x" }, { status: 403 }),
      ),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("No tienes permiso");
    expect(screen.queryByLabelText("Archivo CSV")).not.toBeInTheDocument();
  });

  it("does not carry a picked file or a result into another community", async () => {
    const view = open();
    server.use(
      http.post("*/api/communities/:id/units", () =>
        HttpResponse.json(
          { units_created: 3, skipped: [], total_coefficient: "1.000000" },
          { status: 201 },
        ),
      ),
    );
    await pickAndSubmit();
    expect(await screen.findByText(/3 unidades creadas/)).toBeInTheDocument();
    await view.router.navigate({
      to: "/c/$communityId/unidades",
      params: { communityId: OTHER_COMMUNITY_ID },
    });
    await waitFor(() => {
      expect(screen.queryByText(/3 unidades creadas/)).not.toBeInTheDocument();
    });
  });
});

describe("loading units from a CSV", () => {
  it("sends the picked file as text/csv, reports the result and refreshes the list", async () => {
    open();
    let received: { type: string | null; text: string } | null = null;
    let listed = 0;
    server.use(
      http.get("*/api/communities/:id/units", () => {
        listed += 1;
        return HttpResponse.json(listed === 1 ? [] : [unit("1", "101", "0.400000")]);
      }),
      http.post("*/api/communities/:id/units", async ({ request }) => {
        received = { type: request.headers.get("content-type"), text: await request.text() };
        return HttpResponse.json(
          {
            units_created: 62,
            skipped: [
              {
                line: 4,
                tower: "1",
                number: "102",
                reason: "Already exists with coefficient 0.3985; the file has 0.412",
              },
            ],
            total_coefficient: "96.420000",
          },
          { status: 201 },
        );
      }),
    );
    await pickAndSubmit();
    expect(await screen.findByText("62 unidades creadas.", { exact: false })).toBeInTheDocument();
    expect(screen.getByText(/Total cargado ahora: 96,420000 %/)).toBeInTheDocument();
    expect(screen.getByText(/Resultado de la carga/).closest("p")).toHaveTextContent(
      /^Resultado de la carga\. 62 unidades creadas\. Total cargado ahora: 96,420000 %\.$/,
    );
    expect(screen.getByText("Línea 4").closest("li")).toHaveTextContent(
      "Línea 4: torre 1, número 102",
    );
    expect(
      screen.getByText("Already exists with coefficient 0.3985; the file has 0.412"),
    ).toHaveAttribute("lang", "en");
    expect(received).toEqual({
      type: "text/csv",
      text: "tower,number,coefficient\n1,101,0.400000\n",
    });
    expect(await screen.findByRole("table")).toBeInTheDocument();
    const card = within(screen.getByRole("region", { name: "Cargar unidades desde un CSV" }));
    expect(card.getByLabelText("Archivo CSV")).toHaveValue("");
  });

  it("says when every row already existed", async () => {
    open();
    server.use(
      http.post("*/api/communities/:id/units", () =>
        HttpResponse.json({ units_created: 0, skipped: [], total_coefficient: "0.400000" }),
      ),
    );
    await pickAndSubmit();
    expect(await screen.findByText(/Todas las filas ya existían/)).toBeInTheDocument();
    expect(screen.queryByText(/omitida/)).not.toBeInTheDocument();
  });

  it("says one unit in the singular", async () => {
    open();
    server.use(
      http.post("*/api/communities/:id/units", () =>
        HttpResponse.json(
          {
            units_created: 1,
            skipped: [{ line: 2, tower: "1", number: "1", reason: "x" }],
            total_coefficient: "1.000000",
          },
          { status: 201 },
        ),
      ),
    );
    await pickAndSubmit();
    expect(await screen.findByText(/1 unidad creada\./)).toBeInTheDocument();
    expect(screen.getByText(/1 fila omitida porque la unidad ya existía/)).toBeInTheDocument();
  });

  it("asks for a file, and moves focus to the field, when sending with none picked", async () => {
    open();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Cargar unidades" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Elige un archivo CSV");
    expect(screen.getByRole("button", { name: /Arrastra el archivo/ })).toHaveFocus();
    await user.upload(screen.getByLabelText("Archivo CSV"), csv());
    await screen.findByText(/Listo para enviar/);
    await waitFor(() => {
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });
  });

  it("keeps focus on the button while sending, and ignores a second press", async () => {
    open();
    let posts = 0;
    const gate = Promise.withResolvers<void>();
    server.use(
      http.post("*/api/communities/:id/units", async () => {
        posts += 1;
        await gate.promise;
        return HttpResponse.json(
          { units_created: 1, skipped: [], total_coefficient: "1.000000" },
          { status: 201 },
        );
      }),
    );
    const user = userEvent.setup();
    await user.upload(await screen.findByLabelText("Archivo CSV"), csv());
    await screen.findByText(/Listo para enviar/);
    await user.click(screen.getByRole("button", { name: "Cargar unidades" }));
    const sending = await screen.findByRole("button", { name: "Enviando…" });
    expect(sending).toHaveAttribute("aria-disabled", "true");
    await user.click(sending);
    gate.resolve();
    expect(await screen.findByText(/1 unidad creada/)).toBeInTheDocument();
    expect(posts).toBe(1);
  });

  it("lists the refused rows of a 422 with their line, the backend's text marked as technical", async () => {
    open();
    server.use(
      http.post("*/api/communities/:id/units", () =>
        HttpResponse.json(
          {
            detail: {
              message: "The file has errors",
              errors: [
                { line: 3, message: "Invalid coefficient" },
                { line: 7, message: "Repeats the tower and number of a row above" },
              ],
              truncated: true,
            },
          },
          { status: 422 },
        ),
      ),
    );
    await pickAndSubmit();
    expect(await screen.findByRole("alert")).toHaveTextContent("No se creó ninguna unidad");
    const problem = document.getElementById("units-load-problem");
    if (problem === null) {
      throw new Error("The refused rows are not on the page");
    }
    const rows = within(problem);
    expect(rows.getByText("Línea 3")).toBeInTheDocument();
    expect(rows.getByText("Invalid coefficient")).toHaveAttribute("lang", "en");
    expect(rows.getByText("Línea 7")).toBeInTheDocument();
    expect(problem).toHaveTextContent("Hay más errores");
    expect(screen.getByLabelText("Archivo CSV")).toHaveAccessibleDescription(
      /encabezado tower,number,coefficient.*No se creó ninguna unidad/s,
    );
  });

  it("explains a 409 that would take the total over 100 %", async () => {
    open();
    server.use(
      http.post("*/api/communities/:id/units", () =>
        HttpResponse.json(
          { detail: { message: "Too much", total_coefficient: "100.600000" } },
          { status: 409 },
        ),
      ),
    );
    await pickAndSubmit();
    expect(await screen.findByRole("alert")).toHaveTextContent("el total sería 100,600000 %");
  });

  it.each([
    [408, "tardó demasiado"],
    [413, "demasiado grande"],
    [415, "no es un CSV"],
    [403, "No tienes permiso para cargar"],
    [404, "No encontramos este conjunto"],
    [500, "No pudimos cargar el archivo"],
  ])("answers a %i in Spanish", async (status, text) => {
    open();
    server.use(
      http.post("*/api/communities/:id/units", () =>
        HttpResponse.json({ detail: "English detail" }, { status }),
      ),
    );
    await pickAndSubmit();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(text);
    expect(alert).not.toHaveTextContent("English detail");
  });

  it.each([
    [{ detail: "The community is busy" }, "Otra carga o actualización"],
    [
      {
        detail: {
          message: "Repeated rows",
          errors: [{ line: 5, message: "Repeats the tower and number of a row above" }],
          truncated: false,
        },
      },
      "No se creó ninguna unidad",
    ],
  ])("answers a 409 in Spanish and reads the list again", async (body, text) => {
    open();
    let listed = 0;
    server.use(
      http.get("*/api/communities/:id/units", () => {
        listed += 1;
        return HttpResponse.json([]);
      }),
      http.post("*/api/communities/:id/units", () => HttpResponse.json(body, { status: 409 })),
    );
    await pickAndSubmit();
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    await waitFor(() => {
      expect(listed).toBeGreaterThan(1);
    });
  });

  it("says the file could not be read on a 422 with no row list", async () => {
    open();
    server.use(
      http.post("*/api/communities/:id/units", () =>
        HttpResponse.json(
          { detail: [{ loc: ["body"], msg: "bad", type: "value_error" }] },
          { status: 422 },
        ),
      ),
    );
    await pickAndSubmit();
    expect(await screen.findByRole("alert")).toHaveTextContent("El archivo no se pudo leer");
  });

  it("does not let another file be picked while one is sending", async () => {
    open();
    const gate = Promise.withResolvers<void>();
    server.use(
      http.post("*/api/communities/:id/units", async () => {
        await gate.promise;
        return HttpResponse.json(
          { units_created: 1, skipped: [], total_coefficient: "1.000000" },
          { status: 201 },
        );
      }),
    );
    await pickAndSubmit();
    expect(await screen.findByLabelText("Archivo CSV")).toBeDisabled();
    gate.resolve();
    expect(await screen.findByText(/1 unidad creada/)).toBeInTheDocument();
  });

  it("says the server could not be reached", async () => {
    open();
    server.use(http.post("*/api/communities/:id/units", () => HttpResponse.error()));
    await pickAndSubmit();
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos conectar");
  });

  it("offers to sign in again when the session ended during the upload", async () => {
    open();
    server.use(
      http.post("*/api/communities/:id/units", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    await pickAndSubmit();
    expect(
      await screen.findByText("Tu sesión terminó. Ingresa de nuevo para continuar.", {
        selector: "p",
      }),
    ).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Ingresar" }).length).toBeGreaterThan(0);
  });

  it("clears a previous answer when another file is picked", async () => {
    open();
    server.use(
      http.post("*/api/communities/:id/units", () =>
        HttpResponse.json({ detail: "x" }, { status: 415 }),
      ),
    );
    const user = await pickAndSubmit();
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    await user.upload(screen.getByLabelText("Archivo CSV"), csv());
    await screen.findByText(/Listo para enviar/);
    await waitFor(() => {
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });
  });
});

const TOWERS = [
  unit("A", "101", "20.000000"),
  unit("A", "504", "30.000000"),
  unit("B", "101", "50.000000"),
];
const UPDATE = "Actualizar coeficientes desde un CSV";

const unitsShown = () => screen.getAllByRole("link", { name: /^Ver la unidad/ }).length;

describe("finding units in the list", () => {
  it("narrows the list by tower and by number, says how many are left, and keeps the total", async () => {
    open(MANAGER, TOWERS);
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Torre"), "A");
    expect(unitsShown()).toBe(2);
    expect(screen.getByLabelText("Torre")).toHaveDisplayValue("A");
    expect(screen.getByText("2 de 3 unidades")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Número"), " 50");
    expect(unitsShown()).toBe(1);
    expect(screen.getByRole("link", { name: "Ver la unidad: torre A, apto 504" })).toBeVisible();
    expect(screen.getByRole("link", { name: "Ver la unidad: torre A, apto 504" })).toHaveAttribute(
      "href",
      `/c/${COMMUNITY_ID}/unidades/${unit("A", "504", "").id}`,
    );
    // The total is the community's, whatever the list shows.
    expect(screen.getByText("100,000000")).toBeInTheDocument();
  });

  it("says when nothing matches and brings every unit back", async () => {
    open(MANAGER, TOWERS);
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Torre"), "B");
    await user.type(screen.getByLabelText("Número"), "999");
    expect(screen.getByText("Ninguna unidad coincide con el filtro.")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Ver todas" }));
    expect(unitsShown()).toBe(3);
    expect(screen.getByLabelText("Torre")).toHaveDisplayValue("Todas");
    expect(screen.getByLabelText("Número")).toHaveValue("");
    expect(screen.getByLabelText("Número")).toHaveFocus();
  });

  it("goes back to every tower from the same field, and spaces alone filter nothing", async () => {
    open(MANAGER, TOWERS);
    const user = userEvent.setup();
    const tower = await screen.findByLabelText("Torre");
    await user.selectOptions(tower, "B");
    await user.selectOptions(tower, "Todas");
    expect(unitsShown()).toBe(3);
    await user.type(screen.getByLabelText("Número"), "  ");
    expect(screen.getByText("3 unidades")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Número"), "504");
    expect(screen.getByText("1 de 3 unidades")).toBeInTheDocument();
  });

  it("asks for no tower when there is only one", async () => {
    open(MANAGER, [unit("A", "101", "50.000000"), unit("A", "102", "50.000000")]);
    expect(await screen.findByLabelText("Número")).toBeInTheDocument();
    expect(screen.queryByLabelText("Torre")).not.toBeInTheDocument();
  });

  it("names the units that have no tower", async () => {
    open(MANAGER, [...TOWERS, unit("", "7", "1.000000")]);
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Torre"), "Sin torre");
    expect(unitsShown()).toBe(1);
    expect(screen.getByText("1 de 4 unidades")).toBeInTheDocument();
  });

  it("does not carry the filter into another community", async () => {
    const view = open(MANAGER, TOWERS);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Número"), "504");
    await view.router.navigate({
      to: "/c/$communityId/unidades",
      params: { communityId: OTHER_COMMUNITY_ID },
    });
    await waitFor(() => {
      expect(screen.getByLabelText("Número")).toHaveValue("");
    });
  });
});

async function sendUpdate() {
  const user = userEvent.setup();
  const card = within(await screen.findByRole("region", { name: UPDATE }));
  await user.upload(card.getByLabelText("Archivo CSV"), csv());
  await card.findByText(/Listo para enviar/);
  await user.click(card.getByRole("button", { name: "Actualizar coeficientes" }));
  return card;
}
const updateAnswers = (body: Record<string, unknown>, status = 200) =>
  http.patch("*/api/communities/:id/units", () => HttpResponse.json(body, { status }));

describe("updating coefficients from a CSV", () => {
  it("sends the picked file as text/csv, says what changed and reads the list again", async () => {
    open(MANAGER, TOWERS);
    let received: { type: string | null; text: string } | null = null;
    let updated = false;
    server.use(
      http.get("*/api/communities/:id/units", () =>
        HttpResponse.json(updated ? [unit("A", "101", "9.074420")] : TOWERS),
      ),
      http.patch("*/api/communities/:id/units", async ({ request }) => {
        received = { type: request.headers.get("content-type"), text: await request.text() };
        updated = true;
        return HttpResponse.json({
          units_updated: 2,
          unchanged: [{ line: 4, tower: "B", number: "101" }],
          total_coefficient: "59.074420",
        });
      }),
    );
    const card = await sendUpdate();
    const result = await card.findByText(/2 coeficientes actualizados\./);
    expect(result).toHaveTextContent(
      /^Resultado de la actualización\. 2 coeficientes actualizados\. 1 unidad ya tenía ese coeficiente\. Total cargado ahora: 59,074420 %\.$/,
    );
    expect(received).toEqual({
      type: "text/csv",
      text: "tower,number,coefficient\n1,101,0.400000\n",
    });
    expect(card.getByLabelText("Archivo CSV")).toHaveValue("");
    expect(await screen.findByText("9,074420 %")).toBeInTheDocument();
  });

  it("says when the file changes nothing", async () => {
    open(MANAGER, TOWERS);
    server.use(
      updateAnswers({
        units_updated: 0,
        unchanged: [
          { line: 2, tower: "A", number: "101" },
          { line: 3, tower: "A", number: "504" },
        ],
        total_coefficient: "100.000000",
      }),
    );
    const card = await sendUpdate();
    expect(await card.findByText(/Ningún coeficiente cambió\./)).toBeInTheDocument();
    expect(card.getByText(/2 unidades ya tenían ese coeficiente\./)).toBeInTheDocument();
  });

  it("lists the units that do not exist, and says that nothing changed", async () => {
    open(MANAGER, TOWERS);
    const message = "No unit of the community has this tower and number";
    server.use(
      updateAnswers(
        { detail: { message: "Unknown", errors: [{ line: 2, message }], truncated: false } },
        422,
      ),
    );
    const card = await sendUpdate();
    expect(await card.findByRole("alert")).toHaveTextContent("No se cambió ningún coeficiente");
    expect(card.getByText("Línea 2")).toBeInTheDocument();
    expect(card.getByText(message)).toHaveAttribute("lang", "en");
    expect(card.getByText("Línea 2").closest("li")).toHaveTextContent(
      /^Línea 2 \(detalle técnico: No unit of the community has this tower and number\)$/,
    );
    expect(card.queryByRole("link", { name: "Ingresar" })).not.toBeInTheDocument();
  });

  it("explains a total above the limit, and reads the list again", async () => {
    open(MANAGER, TOWERS);
    let listed = 0;
    server.use(
      http.get("*/api/communities/:id/units", () => {
        listed += 1;
        return HttpResponse.json(TOWERS);
      }),
      updateAnswers({ detail: { message: "Too much", total_coefficient: "100.600000" } }, 409),
    );
    const card = await sendUpdate();
    const alert = await card.findByRole("alert");
    expect(alert).toHaveTextContent("No se cambió ningún coeficiente");
    expect(alert).toHaveTextContent("el total sería 100,600000 %");
    await waitFor(() => {
      expect(listed).toBe(2);
    });
  });

  it("says nothing of unchanged units when every one changed, and clears it for the next file", async () => {
    open(MANAGER, TOWERS);
    server.use(updateAnswers({ units_updated: 1, unchanged: [], total_coefficient: "99.000000" }));
    const card = await sendUpdate();
    expect(await card.findByText(/1 coeficiente actualizado\./)).toBeInTheDocument();
    expect(card.queryByText(/ese coeficiente/)).not.toBeInTheDocument();
    await userEvent.upload(card.getByLabelText("Archivo CSV"), csv());
    await waitFor(() => {
      expect(card.queryByText(/1 coeficiente actualizado\./)).not.toBeInTheDocument();
    });
  });

  it("reads again only the list, and only when the units may have changed", async () => {
    open(CONFIGURER, TOWERS);
    const read = { units: 0, rules: 0 };
    server.use(
      http.get("*/api/communities/:id/units", () => {
        read.units += 1;
        return HttpResponse.json(TOWERS);
      }),
      http.get("*/api/communities/:id/rules", () => {
        read.rules += 1;
        return HttpResponse.json(RULES);
      }),
      updateAnswers({ detail: "x" }, 415),
    );
    const refused = await sendUpdate();
    expect(await refused.findByRole("alert")).toHaveTextContent("no es un CSV");
    expect(refused.queryByText(/Corrige estas filas/)).not.toBeInTheDocument();
    expect(read).toEqual({ units: 1, rules: 1 });
    server.use(updateAnswers({ units_updated: 1, unchanged: [], total_coefficient: "99.000000" }));
    await sendUpdate();
    await waitFor(() => {
      expect(read).toEqual({ units: 2, rules: 1 });
    });
  });

  it("describes the file it expects before anything is sent", async () => {
    open(MANAGER, TOWERS);
    const card = within(await screen.findByRole("region", { name: UPDATE }));
    expect(card.getByLabelText("Archivo CSV")).toHaveAccessibleDescription(
      /tower,number,coefficient/,
    );
  });

  it("says who may not change them", async () => {
    open(MANAGER, TOWERS);
    server.use(updateAnswers({ detail: "x" }, 403));
    const card = await sendUpdate();
    expect(await card.findByRole("alert")).toHaveTextContent(
      "No tienes permiso para cambiar los coeficientes",
    );
  });

  it("is offered only when there are units to change", async () => {
    open();
    expect(await screen.findByText(/Todavía no hay unidades/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: UPDATE })).not.toBeInTheDocument();
  });
});

async function loadTooMuch() {
  server.use(
    http.post("*/api/communities/:id/units", () =>
      HttpResponse.json(
        { detail: { message: "Too much", total_coefficient: "190.000000" } },
        { status: 409 },
      ),
    ),
  );
  const user = userEvent.setup();
  const card = within(await screen.findByRole("region", { name: "Cargar unidades desde un CSV" }));
  await user.upload(card.getByLabelText("Archivo CSV"), csv());
  await card.findByText(/Listo para enviar/);
  await user.click(card.getByRole("button", { name: "Cargar unidades" }));
  return card.findByRole("alert");
}

describe("loading a new tower into a community that adds up to 100 %", () => {
  it("says to lower the current coefficients first", async () => {
    open(MANAGER, TOWERS);
    const alert = await loadTooMuch();
    expect(alert).toHaveTextContent("el total sería 190,000000 %");
    expect(alert).toHaveTextContent("baja primero los coeficientes de las unidades actuales");
  });

  it("does not say it when there are no units yet: the file itself is wrong", async () => {
    open();
    await screen.findByText(/Todavía no hay unidades/);
    expect(await loadTooMuch()).not.toHaveTextContent("baja primero");
  });
});
