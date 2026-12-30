import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { COMMUNITY_ID, STANDING, communityHandlers, unitBody } from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import type { MyStanding } from "../../api/generated/model";
import { setAccessToken } from "../../auth/session";

const UNIT = unitBody("2", "504", "0.412000");
const PAGE = `/c/${COMMUNITY_ID}/unidades/${UNIT.id}`;
const MANAGER: MyStanding = { ...STANDING, permissions: ["units.manage"] };
const CONFIGURER: MyStanding = {
  ...STANDING,
  permissions: ["units.manage", "community.configure"],
};

function relation(over: Record<string, unknown>) {
  return {
    id: "r1",
    person_id: "p1",
    unit_id: UNIT.id,
    kind: "owner",
    slot: 1,
    sponsor_person_id: null,
    valid_from: "2021-03-12T05:00:00Z",
    valid_until: null,
    not_renewing: false,
    full_name: "Carlos Gómez",
    is_minor: false,
    has_account: true,
    ...over,
  };
}

const CARLOS = relation({});
const LUISA = relation({
  id: "r2",
  person_id: "p2",
  kind: "tenant",
  full_name: "Luisa Ortiz",
  valid_from: "2026-02-01T05:00:00Z",
  valid_until: "2027-02-01T05:00:00Z",
  not_renewing: true,
});
const MATEO = relation({
  id: "r3",
  person_id: "p3",
  kind: "household",
  sponsor_person_id: "p2",
  full_name: "Mateo Ortiz",
  is_minor: true,
  has_account: false,
});
const ROSA = relation({
  id: "r4",
  person_id: "p4",
  kind: "household",
  sponsor_person_id: "p2",
  slot: 2,
  full_name: "Rosa Díaz",
  has_account: false,
});

const CHANGE = {
  id: "c1",
  previous_coefficient: "0.410000",
  new_coefficient: "0.412000",
  changed_by: "a1",
  changed_by_name: "Laura Pérez",
  by_platform: false,
  changed_at: "2026-11-28T15:00:00Z",
};

function open(
  options: {
    standing?: MyStanding;
    relations?: unknown[];
    changes?: unknown[];
    owing?: boolean;
  } = {},
) {
  setAccessToken("token-1");
  server.use(
    ...communityHandlers(options.standing ?? MANAGER),
    http.get("*/api/communities/:id/units/:unit", () => HttpResponse.json(UNIT)),
    http.get("*/api/communities/:id/units/:unit/relations", () =>
      HttpResponse.json(options.relations ?? [CARLOS, LUISA, MATEO, ROSA]),
    ),
    http.get("*/api/communities/:id/units/:unit/coefficient-changes", () =>
      HttpResponse.json(options.changes ?? [CHANGE]),
    ),
    http.get("*/api/communities/:id/account-status/units/:unit/standing", () =>
      HttpResponse.json({
        unit_id: UNIT.id,
        in_good_standing: options.owing !== true,
        open_items: [],
      }),
    ),
  );
  return renderAt(PAGE);
}

async function heading() {
  return screen.findByRole("heading", { level: 1, name: "Torre 2, apto 504" });
}

/** What can be done with a person waits under their row until it is pressed. */
async function openRow(name: string): Promise<HTMLElement> {
  await userEvent.setup().click(screen.getByRole("button", { name: new RegExp(`^${name}`) }));
  return rowOf(name);
}

function rowOf(name: string): HTMLElement {
  const row = screen.getByText(name).closest(".person");
  if (!(row instanceof HTMLElement)) {
    throw new Error(`No row for ${name}`);
  }
  return row;
}

describe("unit people screen", () => {
  it("shows owners, tenants and household with their dates and states", async () => {
    open();
    await heading();
    expect(screen.getByText("Desde el 12 mar 2021 · Con cuenta")).toBeInTheDocument();
    expect(screen.getByText("Hasta el 31 ene 2027 · Con cuenta")).toBeInTheDocument();
    expect(screen.getByText("No renueva")).toBeInTheDocument();
    expect(screen.getByText("Desde el 12 mar 2021 · Menor de edad")).toBeInTheDocument();
    expect(screen.getByText("Desde el 12 mar 2021 · Sin cuenta")).toBeInTheDocument();
    expect(screen.getByText("0,412000 %")).toBeInTheDocument();
    expect(
      await screen.findByText("Laura Pérez lo cambió de 0,410000 % a 0,412000 %."),
    ).toBeVisible();
    expect(
      within(screen.getByRole("navigation", { name: "Ruta" })).getByRole("link", {
        name: "Unidades",
      }),
    ).toHaveAttribute("href", `/c/${COMMUNITY_ID}/unidades`);
  });

  it("keeps what can be done with a person closed until their row is pressed", async () => {
    open();
    await heading();
    const row = screen.getByRole("button", { name: /^Luisa Ortiz/ });
    expect(row).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: "Cerrar relación" })).not.toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(row);
    expect(row).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Contrato del 1 feb 2026 al 31 ene 2027.")).toBeVisible();
    expect(screen.getByText(/^El propietario registra a los arrendatarios/)).toBeVisible();
    expect(screen.getAllByRole("button", { name: "Cerrar relación" })).toHaveLength(1);
    await user.click(row);
    expect(screen.queryByRole("button", { name: "Cerrar relación" })).not.toBeInTheDocument();
    await openRow("Mateo Ortiz");
    expect(within(rowOf("Mateo Ortiz")).getByText("A cargo de Luisa Ortiz.")).toBeVisible();
  });

  it("says the unit is up to date", async () => {
    open();
    expect(await screen.findByText("Al día")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Ver en Estado de cuenta" })).not.toBeInTheDocument();
  });

  it("says the unit owes something, and leads to it", async () => {
    open({ owing: true });
    expect(await screen.findByText("Con pendientes")).toBeInTheDocument();
    expect(screen.queryByText("Al día")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver en Estado de cuenta" })).toHaveAttribute(
      "href",
      `/c/${COMMUNITY_ID}/estado-de-cuenta?unidad=${UNIT.id}`,
    );
  });

  it("never says a unit is up to date when it could not be known", async () => {
    open();
    server.use(
      http.get("*/api/communities/:id/account-status/units/:unit/standing", () =>
        HttpResponse.json({ detail: "x" }, { status: 403 }),
      ),
    );
    await heading();
    expect(
      await screen.findByText("No pudimos consultar si la unidad está al día."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Al día")).not.toBeInTheDocument();
  });

  it("explains an empty unit and that a household needs an owner first", async () => {
    open({ relations: [], changes: [] });
    await heading();
    expect(screen.getAllByText(/^Nadie registrado todavía\./)).toHaveLength(3);
    expect(screen.getByText(/primero se registra un propietario/)).toBeInTheDocument();
    expect(await screen.findByText("El coeficiente nunca se ha cambiado.")).toBeInTheDocument();
  });

  it("closes a relation only after the confirmation, and reads the list again", async () => {
    let closed = 0;
    open();
    server.use(
      http.post("*/api/communities/:id/units/:unit/relations/:rel/close", () => {
        closed += 1;
        return HttpResponse.json([]);
      }),
    );
    await heading();
    const user = userEvent.setup();
    const row = await openRow("Rosa Díaz");
    await user.click(within(row).getByRole("button", { name: "Cerrar relación" }));
    expect(closed).toBe(0);
    await user.click(within(row).getByRole("button", { name: "Cancelar" }));
    await user.click(within(row).getByRole("button", { name: "Cerrar relación" }));
    await user.click(within(row).getByRole("button", { name: "Sí, cerrar" }));
    expect(await screen.findByText("La relación quedó cerrada.")).toBeInTheDocument();
    expect(closed).toBe(1);
  });

  it("says in Spanish why a relation could not be closed", async () => {
    open();
    server.use(
      http.post("*/api/communities/:id/units/:unit/relations/:rel/close", () =>
        HttpResponse.json({ detail: "x" }, { status: 404 }),
      ),
    );
    await heading();
    const user = userEvent.setup();
    const row = await openRow("Rosa Díaz");
    await user.click(within(row).getByRole("button", { name: "Cerrar relación" }));
    await user.click(within(row).getByRole("button", { name: "Sí, cerrar" }));
    expect(await within(row).findByRole("alert")).toHaveTextContent(
      "Esa relación ya no existe: puede que otra persona la cerró.",
    );
  });

  it("resends an invitation to an adult without an account, never to a minor", async () => {
    open();
    server.use(
      http.post("*/api/communities/:id/people/:person/invitation", () =>
        HttpResponse.json({ outcome: "invited" }),
      ),
    );
    await heading();
    await openRow("Mateo Ortiz");
    expect(screen.queryByRole("button", { name: "Reenviar invitación" })).not.toBeInTheDocument();
    await openRow("Rosa Díaz");
    await userEvent.setup().click(screen.getByRole("button", { name: "Reenviar invitación" }));
    expect(await screen.findByText("Le enviamos la invitación otra vez.")).toBeInTheDocument();
  });

  it("tells when the invitation linked an account that already existed", async () => {
    open();
    server.use(
      http.post("*/api/communities/:id/people/:person/invitation", () =>
        HttpResponse.json({ outcome: "linked" }),
      ),
    );
    await heading();
    await openRow("Rosa Díaz");
    await userEvent.setup().click(screen.getByRole("button", { name: "Reenviar invitación" }));
    expect(await screen.findByText(/ya tenía cuenta/)).toBeInTheDocument();
  });

  it("refuses an invitation the backend refuses", async () => {
    open();
    server.use(
      http.post("*/api/communities/:id/people/:person/invitation", () =>
        HttpResponse.json({ detail: "x" }, { status: 409 }),
      ),
    );
    await heading();
    await openRow("Rosa Díaz");
    await userEvent.setup().click(screen.getByRole("button", { name: "Reenviar invitación" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("ya activó su cuenta");
  });

  it("shortens a lease with the new last day", async () => {
    let sent: unknown = null;
    open();
    server.use(
      http.post(
        "*/api/communities/:id/units/:unit/relations/:rel/lease-end",
        async ({ request }) => {
          sent = await request.json();
          return HttpResponse.json([]);
        },
      ),
    );
    await heading();
    const user = userEvent.setup();
    await openRow("Luisa Ortiz");
    await user.click(screen.getByRole("button", { name: "Acortar contrato" }));
    await user.type(screen.getByLabelText("Nuevo último día del contrato"), "2027-01-15");
    await user.click(screen.getByRole("button", { name: "Guardar fecha" }));
    expect(await screen.findByText("El contrato quedó con su nueva fecha.")).toBeInTheDocument();
    expect(sent).toEqual({ end: "2027-01-15" });
  });

  it("shows why a lease cannot be shortened and lets the person cancel", async () => {
    open();
    server.use(
      http.post("*/api/communities/:id/units/:unit/relations/:rel/lease-end", () =>
        HttpResponse.json({ detail: "x" }, { status: 422 }),
      ),
    );
    await heading();
    const user = userEvent.setup();
    const row = await openRow("Luisa Ortiz");
    await user.click(within(row).getByRole("button", { name: "Acortar contrato" }));
    await user.click(within(row).getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByLabelText("Nuevo último día del contrato")).not.toBeInTheDocument();
    await user.click(within(row).getByRole("button", { name: "Acortar contrato" }));
    await user.type(screen.getByLabelText("Nuevo último día del contrato"), "2027-01-15");
    await user.click(screen.getByRole("button", { name: "Guardar fecha" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("La fecha no es válida");
  });

  it("registers a new owner with document and email", async () => {
    let sent: unknown = null;
    open({ relations: [] });
    server.use(
      http.post("*/api/communities/:id/units/:unit/owners", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({ person_id: "p9", relation: CARLOS }, { status: 201 });
      }),
    );
    await heading();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Agregar propietario" }));
    await user.type(screen.getByLabelText("Nombre completo"), "Ana Beltrán");
    await user.type(screen.getByLabelText("Número de documento"), "12345");
    await user.type(screen.getByLabelText(/Correo electrónico/), "ana@correo.com");
    await user.selectOptions(screen.getByLabelText("Tipo de documento"), "CE");
    await user.click(screen.getByRole("button", { name: "Registrar propietario" }));
    expect(
      await screen.findByText("La persona quedó registrada en la unidad."),
    ).toBeInTheDocument();
    expect(sent).toEqual({
      person: {
        full_name: "Ana Beltrán",
        is_minor: false,
        document_type: "CE",
        document_number: "12345",
        email: "ana@correo.com",
      },
    });
  });

  it("registers a minor in the household under a sponsor, with no document or email", async () => {
    let sent: unknown = null;
    open({ relations: [CARLOS] });
    server.use(
      http.post("*/api/communities/:id/units/:unit/household", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({ person_id: "p9", relation: MATEO }, { status: 201 });
      }),
    );
    await heading();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Agregar al hogar" }));
    await user.type(screen.getByLabelText("Nombre completo"), "Sofía Gómez");
    await user.click(screen.getByLabelText(/Es menor de edad/));
    expect(screen.queryByLabelText("Número de documento")).not.toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("A cargo de"), "p1");
    await user.click(screen.getByRole("button", { name: "Registrar en el hogar" }));
    expect(
      await screen.findByText("La persona quedó registrada en la unidad."),
    ).toBeInTheDocument();
    expect(sent).toEqual({
      person: { full_name: "Sofía Gómez", is_minor: true },
      sponsor_person_id: "p1",
    });
  });

  it("asks for what is missing before sending anything", async () => {
    open({ relations: [CARLOS] });
    await heading();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Agregar al hogar" }));
    await user.type(screen.getByLabelText("Nombre completo"), "Sofía Gómez");
    await user.click(screen.getByLabelText(/Es menor de edad/));
    await user.click(screen.getByRole("button", { name: "Registrar en el hogar" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Completa los datos que faltan.");
  });

  it("explains a refused registration and reads the unit again", async () => {
    let reads = 0;
    open({ relations: [] });
    server.use(
      http.get("*/api/communities/:id/units/:unit/relations", () => {
        reads += 1;
        return HttpResponse.json([]);
      }),
      http.post("*/api/communities/:id/units/:unit/owners", () =>
        HttpResponse.json({ detail: "x" }, { status: 409 }),
      ),
    );
    await heading();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Agregar propietario" }));
    await user.type(screen.getByLabelText("Nombre completo"), "Ana Beltrán");
    await user.type(screen.getByLabelText("Número de documento"), "12345");
    await user.type(screen.getByLabelText(/Correo electrónico/), "ana@correo.com");
    await user.click(screen.getByRole("button", { name: "Registrar propietario" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No se pudo registrar");
    await waitFor(() => {
      expect(reads).toBeGreaterThan(1);
    });
    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(screen.getByRole("button", { name: "Agregar propietario" })).toBeInTheDocument();
  });

  it("registers an already registered person picked by name, with the permission", async () => {
    let sent: unknown = null;
    open({ standing: CONFIGURER, relations: [] });
    server.use(
      http.get("*/api/communities/:id/people", () =>
        HttpResponse.json({
          items: [{ id: "p7", full_name: "Marta Rojas", has_account: true }],
          total: 1,
          unlisted_household_members: 0,
        }),
      ),
      http.post("*/api/communities/:id/units/:unit/owners", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({ person_id: "p7", relation: CARLOS }, { status: 201 });
      }),
    );
    await heading();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Agregar propietario" }));
    await user.click(screen.getByLabelText("Persona ya registrada"));
    expect(screen.getByText("Escribe parte del nombre para buscarla.")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Buscar por nombre"), "Mar");
    await user.selectOptions(await screen.findByLabelText("Persona registrada"), "p7");
    await user.click(screen.getByRole("button", { name: "Registrar propietario" }));
    expect(
      await screen.findByText("La persona quedó registrada en la unidad."),
    ).toBeInTheDocument();
    expect(sent).toEqual({ person_id: "p7" });
  });

  it("does not offer an already registered person without the permission to list people", async () => {
    open({ relations: [] });
    await heading();
    await userEvent.setup().click(screen.getByRole("button", { name: "Agregar propietario" }));
    expect(screen.getByLabelText("Persona nueva")).toBeInTheDocument();
    expect(screen.queryByLabelText("Persona ya registrada")).not.toBeInTheDocument();
  });

  it("offers only the tenant as sponsor while the unit is leased", async () => {
    open({ relations: [CARLOS, LUISA] });
    await heading();
    await userEvent.setup().click(screen.getByRole("button", { name: "Agregar al hogar" }));
    const options = within(screen.getByLabelText("A cargo de")).getAllByRole("option");
    expect(options.map((option) => option.textContent)).toEqual([
      "Elige quién lo tiene a cargo",
      "Luisa Ortiz",
    ]);
  });

  it("limits the new last day of a lease to after its start and before its current end", async () => {
    open({
      relations: [
        CARLOS,
        { ...LUISA, valid_from: "2099-02-01T05:00:00Z", valid_until: "2100-02-01T05:00:00Z" },
      ],
    });
    await heading();
    await openRow("Luisa Ortiz");
    await userEvent.setup().click(screen.getByRole("button", { name: "Acortar contrato" }));
    const input = screen.getByLabelText("Nuevo último día del contrato");
    expect(input).toHaveAttribute("min", "2099-02-01");
    expect(input).toHaveAttribute("max", "2100-01-30");
  });

  it("changes the coefficient and reads the exact new total", async () => {
    let sent: unknown = null;
    open();
    server.use(
      http.patch("*/api/communities/:id/units/:unit", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({
          unit: { ...UNIT, coefficient: "0.500000" },
          changed: true,
          total_coefficient: "99.950000",
        });
      }),
    );
    await heading();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Cambiar coeficiente" }));
    const input = screen.getByLabelText(/Nuevo coeficiente/);
    await user.clear(input);
    await user.type(input, "0,5");
    expect(screen.getByRole("button", { name: "Guardar coeficiente" })).toBeDisabled();
    expect(screen.getByText(/Escribe un número con punto decimal/)).toBeInTheDocument();
    await user.clear(input);
    await user.type(input, "0.500000");
    await user.click(screen.getByRole("button", { name: "Guardar coeficiente" }));
    expect(
      await screen.findByText("Coeficiente guardado. El total del conjunto es 99,950000 %."),
    ).toBeInTheDocument();
    expect(sent).toEqual({ coefficient: "0.500000" });
  });

  it("says nothing changed when the coefficient was already that one", async () => {
    open();
    server.use(
      http.patch("*/api/communities/:id/units/:unit", () =>
        HttpResponse.json({ unit: UNIT, changed: false, total_coefficient: "100.000000" }),
      ),
    );
    await heading();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Cambiar coeficiente" }));
    await user.click(screen.getByRole("button", { name: "Guardar coeficiente" }));
    expect(await screen.findByText(/no cambió nada/)).toBeInTheDocument();
  });

  it("shows a coefficient the total cannot take, and lets the person cancel", async () => {
    open();
    server.use(
      http.patch("*/api/communities/:id/units/:unit", () =>
        HttpResponse.json({ detail: "x" }, { status: 409 }),
      ),
    );
    await heading();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Cambiar coeficiente" }));
    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    await user.click(screen.getByRole("button", { name: "Cambiar coeficiente" }));
    await user.click(screen.getByRole("button", { name: "Guardar coeficiente" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("pasaría de 100 %");
  });

  it("names the platform in the history when it changed the coefficient", async () => {
    open({ changes: [{ ...CHANGE, by_platform: true, changed_by_name: null }] });
    await heading();
    expect(await screen.findByText(/La plataforma lo cambió/)).toBeInTheDocument();
  });

  it("names someone from the administration when the name is unknown", async () => {
    open({ changes: [{ ...CHANGE, changed_by_name: null }] });
    await heading();
    expect(await screen.findByText(/Alguien de la administración lo cambió/)).toBeInTheDocument();
  });

  it.each([
    [404, "No encontramos esta unidad en este conjunto."],
    [403, "No tienes permiso para ver las personas de esta unidad."],
    [401, "Tu sesión terminó."],
  ] as const)("tells a %i on the unit apart from the other failures", async (status, text) => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers(MANAGER),
      http.get("*/api/communities/:id/units/:unit", () =>
        HttpResponse.json({ detail: "x" }, { status }),
      ),
      http.get("*/api/communities/:id/units/:unit/relations", () => HttpResponse.json([])),
      http.get("*/api/communities/:id/units/:unit/coefficient-changes", () =>
        HttpResponse.json([]),
      ),
    );
    renderAt(PAGE);
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
  });

  it("offers a retry after a server failure and then shows the unit", async () => {
    let fail = true;
    setAccessToken("token-1");
    server.use(
      ...communityHandlers(MANAGER),
      http.get("*/api/communities/:id/units/:unit", () =>
        fail ? HttpResponse.json({ detail: "x" }, { status: 500 }) : HttpResponse.json(UNIT),
      ),
      http.get("*/api/communities/:id/units/:unit/relations", () => HttpResponse.json([CARLOS])),
      http.get("*/api/communities/:id/units/:unit/coefficient-changes", () =>
        HttpResponse.json([]),
      ),
    );
    renderAt(PAGE);
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos cargar la unidad.");
    fail = false;
    await userEvent.setup().click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await heading()).toBeInTheDocument();
  });

  it("says the history could not be loaded without hiding the people", async () => {
    open();
    server.use(
      http.get("*/api/communities/:id/units/:unit/coefficient-changes", () =>
        HttpResponse.json({ detail: "x" }, { status: 500 }),
      ),
    );
    await heading();
    expect(await screen.findByText("No pudimos cargar el historial.")).toBeInTheDocument();
    expect(screen.getByText("Carlos Gómez")).toBeInTheDocument();
  });
});
