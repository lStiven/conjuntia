import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { COMMUNITY_ID, STANDING, communityHandlers } from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import type { MyStanding } from "../../api/generated/model";
import { setAccessToken } from "../../auth/session";

const PAGE = `/c/${COMMUNITY_ID}/roles`;
const CONFIGURER: MyStanding = { ...STANDING, permissions: ["community.configure"] };

const ADMIN = {
  id: "role-admin",
  name: "Administrador",
  permissions: ["community.configure", "units.manage", "gatehouse.operate"],
  system: true,
};
const GUARD = {
  id: "role-guard",
  name: "Portero",
  permissions: ["gatehouse.operate"],
  system: true,
};
const COUNCIL = {
  id: "role-council",
  name: "Consejo",
  permissions: ["reservations.approve", "service_requests.handle"],
  system: false,
};

const LAURA = {
  id: "as1",
  person_id: "p1",
  person_full_name: "Laura Pérez",
  role_id: "role-admin",
  granted_by: "a0",
  granted_by_name: null,
  valid_from: "2026-03-03T05:00:00Z",
  valid_until: null,
};
const MARTA = {
  id: "as2",
  person_id: "p2",
  person_full_name: "Marta Quintero",
  role_id: "role-council",
  granted_by: "a1",
  granted_by_name: "Laura Pérez",
  valid_from: "2026-04-01T05:00:00Z",
  valid_until: "2027-03-31T05:00:00Z",
};

const CHANGE = {
  id: "ch1",
  previous_permissions: ["reservations.approve"],
  new_permissions: ["reservations.approve", "service_requests.handle"],
  changed_by: "a1",
  changed_by_name: "Laura Pérez",
  changed_at: "2026-06-01T15:00:00Z",
};

const JORGE = { id: "p5", full_name: "Jorge Ramírez", has_account: true };

function open(options: { roles?: unknown[]; assignments?: unknown[]; changes?: unknown[] } = {}) {
  setAccessToken("token-1");
  server.use(
    ...communityHandlers(CONFIGURER),
    http.get("*/api/communities/:id/roles", () =>
      HttpResponse.json(options.roles ?? [ADMIN, GUARD, COUNCIL]),
    ),
    http.get("*/api/communities/:id/role-assignments", () =>
      HttpResponse.json(options.assignments ?? [LAURA, MARTA]),
    ),
    http.get("*/api/communities/:id/roles/:role/changes", () =>
      HttpResponse.json(options.changes ?? [CHANGE]),
    ),
  );
  return renderAt(PAGE);
}

async function loaded() {
  return screen.findByRole("heading", { name: "Roles del conjunto" });
}

function itemOf(name: string): HTMLElement {
  const item = Array.from(document.querySelectorAll<HTMLElement>(".role-item")).find(
    (candidate) => within(candidate).queryByText(name) !== null,
  );
  if (item === undefined) {
    throw new Error(`No role ${name}`);
  }
  return item;
}

function cardOf(title: string): HTMLElement {
  const card = screen.getByRole("heading", { name: title }).closest("section");
  if (card === null) {
    throw new Error(`No card ${title}`);
  }
  return card;
}

function peopleHandler() {
  return http.get("*/api/communities/:id/people", () =>
    HttpResponse.json({ items: [JORGE], total: 1, unlisted_household_members: 0 }),
  );
}

describe("roles screen", () => {
  it("lists roles with their permissions and who holds them", async () => {
    open();
    await loaded();
    expect(screen.getByText("3 roles")).toBeInTheDocument();
    expect(within(itemOf("Portero")).getByText("Operar la portería")).toBeInTheDocument();
    expect(within(itemOf("Consejo")).getByText("Creado en el conjunto")).toBeInTheDocument();
    expect(within(itemOf("Administrador")).getByText("Del sistema")).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Asignaciones de roles" });
    expect(within(table).getAllByText("Laura Pérez")).toHaveLength(2);
    expect(within(table).getByText("Plataforma")).toBeInTheDocument();
    expect(within(table).getByText("Sin fecha de fin")).toBeInTheDocument();
    // The stored end is the next local midnight: the last day is the day before.
    expect(within(table).getByText(/30 de mar de 2027/)).toBeInTheDocument();
    expect(screen.getByText("2 vigentes")).toBeInTheDocument();
  });

  it("does not let a system role be edited", async () => {
    open();
    await loaded();
    const guard = itemOf("Portero");
    expect(within(guard).queryByRole("button", { name: "Editar permisos" })).toBeNull();
    expect(within(guard).getByText("Los roles del sistema no se editan.")).toBeVisible();
  });

  it("creates a role with a name and permissions", async () => {
    let sent: unknown = null;
    open();
    server.use(
      http.post("*/api/communities/:id/roles", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(
          {
            id: "role-new",
            name: "Convivencia",
            permissions: ["service_requests.handle"],
            system: false,
          },
          { status: 201 },
        );
      }),
    );
    await loaded();
    const user = userEvent.setup();
    const card = cardOf("Crear un rol");
    await user.click(within(card).getByRole("button", { name: "Crear rol" }));
    expect(within(card).getByRole("alert")).toHaveTextContent(
      "Escribe el nombre y elige al menos un permiso.",
    );
    await user.type(within(card).getByLabelText(/Nombre del rol/), "Convivencia");
    await user.click(within(card).getByLabelText("Atender solicitudes"));
    await user.click(within(card).getByRole("button", { name: "Crear rol" }));
    expect(await within(card).findByText("Creaste el rol «Convivencia».")).toBeInTheDocument();
    expect(sent).toEqual({ name: "Convivencia", permissions: ["service_requests.handle"] });
  });

  it.each([
    [409, "Ya existe un rol con ese nombre."],
    [403, "No puedes crear un rol con permisos que tú no tienes."],
    [422, "El nombre o los permisos no son válidos"],
  ] as const)("explains a %i when creating a role", async (status, text) => {
    open();
    server.use(
      http.post("*/api/communities/:id/roles", () =>
        HttpResponse.json({ detail: "x" }, { status }),
      ),
    );
    await loaded();
    const user = userEvent.setup();
    const card = cardOf("Crear un rol");
    await user.type(within(card).getByLabelText(/Nombre del rol/), "Convivencia");
    await user.click(within(card).getByLabelText("Operar la portería"));
    await user.click(within(card).getByRole("button", { name: "Crear rol" }));
    expect(await within(card).findByRole("alert")).toHaveTextContent(text);
  });

  it("edits a custom role's permissions and says they apply at once", async () => {
    let sent: unknown = null;
    open();
    server.use(
      http.patch("*/api/communities/:id/roles/:role", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({ ...COUNCIL, permissions: ["reservations.approve"] });
      }),
    );
    await loaded();
    const user = userEvent.setup();
    const item = itemOf("Consejo");
    await user.click(within(item).getByRole("button", { name: "Editar permisos" }));
    expect(within(item).getByText(/valen desde ya/)).toBeInTheDocument();
    await user.click(within(item).getByLabelText("Atender solicitudes"));
    await user.click(within(item).getByRole("button", { name: "Guardar permisos" }));
    expect(await within(item).findByText("Los permisos quedaron guardados.")).toBeInTheDocument();
    expect(sent).toEqual({ permissions: ["reservations.approve"] });
  });

  it("refuses to save a role with no permission, and lets the person cancel", async () => {
    open();
    await loaded();
    const user = userEvent.setup();
    const item = itemOf("Consejo");
    await user.click(within(item).getByRole("button", { name: "Editar permisos" }));
    await user.click(within(item).getByLabelText("Aprobar reservas"));
    await user.click(within(item).getByLabelText("Atender solicitudes"));
    await user.click(within(item).getByRole("button", { name: "Guardar permisos" }));
    expect(within(item).getByRole("alert")).toHaveTextContent("Elige al menos un permiso.");
    await user.click(within(item).getByRole("button", { name: "Cancelar" }));
    expect(within(item).getByText("Aprobar reservas")).toBeInTheDocument();
  });

  it("explains why a role could not be edited", async () => {
    open();
    server.use(
      http.patch("*/api/communities/:id/roles/:role", () =>
        HttpResponse.json({ detail: "x" }, { status: 403 }),
      ),
    );
    await loaded();
    const user = userEvent.setup();
    const item = itemOf("Consejo");
    await user.click(within(item).getByRole("button", { name: "Editar permisos" }));
    await user.click(within(item).getByRole("button", { name: "Guardar permisos" }));
    expect(await within(item).findByRole("alert")).toHaveTextContent("No puedes editar este rol");
  });

  it("shows a role's history only when asked, with who changed what", async () => {
    open();
    await loaded();
    const user = userEvent.setup();
    const item = itemOf("Consejo");
    expect(within(item).queryByText(/cambió los permisos/)).not.toBeInTheDocument();
    await user.click(within(item).getByRole("button", { name: "Historial" }));
    expect(
      await within(item).findByText(
        "Laura Pérez cambió los permisos de «Aprobar reservas» a «Aprobar reservas, Atender solicitudes».",
      ),
    ).toBeInTheDocument();
    await user.click(within(item).getByRole("button", { name: "Ocultar historial" }));
    expect(within(item).queryByText(/cambió los permisos/)).not.toBeInTheDocument();
  });

  it("says a role was never edited", async () => {
    open({ changes: [] });
    await loaded();
    await userEvent
      .setup()
      .click(within(itemOf("Consejo")).getByRole("button", { name: "Historial" }));
    expect(await screen.findByText("Este rol nunca se ha editado.")).toBeInTheDocument();
  });

  it("names someone from the administration when a change has no name", async () => {
    open({ changes: [{ ...CHANGE, changed_by_name: null, previous_permissions: [] }] });
    await loaded();
    await userEvent
      .setup()
      .click(within(itemOf("Consejo")).getByRole("button", { name: "Historial" }));
    expect(
      await screen.findByText(/Alguien de la administración cambió los permisos de «ninguno»/),
    ).toBeInTheDocument();
  });

  it("explains a history that could not be read", async () => {
    open();
    server.use(
      http.get("*/api/communities/:id/roles/:role/changes", () =>
        HttpResponse.json({ detail: "x" }, { status: 404 }),
      ),
    );
    await loaded();
    await userEvent
      .setup()
      .click(within(itemOf("Consejo")).getByRole("button", { name: "Historial" }));
    expect(await screen.findByText("Ese rol ya no existe.")).toBeInTheDocument();
  });

  it("assigns a role to a person found by name, with an optional end", async () => {
    let sent: unknown = null;
    open();
    server.use(
      peopleHandler(),
      http.post("*/api/communities/:id/role-assignments", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(
          {
            ...LAURA,
            id: "as9",
            person_id: "p5",
            person_full_name: "Jorge Ramírez",
            role_id: "role-guard",
          },
          { status: 201 },
        );
      }),
    );
    await loaded();
    const user = userEvent.setup();
    const card = cardOf("Asignar un rol");
    await user.click(within(card).getByRole("button", { name: "Asignar rol" }));
    expect(within(card).getByRole("alert")).toHaveTextContent("Elige una persona y un rol.");
    await user.type(within(card).getByLabelText("Buscar por nombre"), "Jor");
    await user.selectOptions(await within(card).findByLabelText("Persona registrada"), "p5");
    await user.selectOptions(within(card).getByLabelText("Rol"), "role-guard");
    await user.type(within(card).getByLabelText(/Hasta/), "2027-12-31");
    await user.click(within(card).getByRole("button", { name: "Asignar rol" }));
    expect(
      await within(card).findByText("Jorge Ramírez ahora tiene el rol «Portero»."),
    ).toBeInTheDocument();
    expect(sent).toEqual({ person_id: "p5", role_id: "role-guard", until: "2027-12-31" });
  });

  it("explains a refused assignment", async () => {
    open();
    server.use(
      peopleHandler(),
      http.post("*/api/communities/:id/role-assignments", () =>
        HttpResponse.json({ detail: "x" }, { status: 409 }),
      ),
    );
    await loaded();
    const user = userEvent.setup();
    const card = cardOf("Asignar un rol");
    await user.type(within(card).getByLabelText("Buscar por nombre"), "Jor");
    await user.selectOptions(await within(card).findByLabelText("Persona registrada"), "p5");
    await user.selectOptions(within(card).getByLabelText("Rol"), "role-guard");
    await user.click(within(card).getByRole("button", { name: "Asignar rol" }));
    expect(await within(card).findByRole("alert")).toHaveTextContent("ya tiene ese rol");
  });

  it("ends an assignment only after the confirmation", async () => {
    let ended = 0;
    open();
    server.use(
      http.post("*/api/communities/:id/role-assignments/:assignment/end", () => {
        ended += 1;
        return HttpResponse.json({ ...MARTA, valid_until: "2026-12-13T05:00:00Z" });
      }),
    );
    await loaded();
    const user = userEvent.setup();
    const name = "Terminar: Marta Quintero, Consejo";
    await user.click(screen.getByRole("button", { name }));
    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(ended).toBe(0);
    await user.click(screen.getByRole("button", { name }));
    await user.click(screen.getByRole("button", { name: "Sí, terminar" }));
    await screen.findByRole("button", { name });
    expect(ended).toBe(1);
    expect(screen.getByText("La asignación terminó.")).toBeInTheDocument();
  });

  it("keeps at least one administrator: the refusal is explained", async () => {
    open();
    server.use(
      http.post("*/api/communities/:id/role-assignments/:assignment/end", () =>
        HttpResponse.json({ detail: "x" }, { status: 409 }),
      ),
    );
    await loaded();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Terminar: Laura Pérez, Administrador" }));
    await user.click(screen.getByRole("button", { name: "Sí, terminar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("al menos un administrador");
  });

  it("says nobody holds a role yet", async () => {
    open({ assignments: [] });
    await loaded();
    expect(screen.getByText("Nadie tiene un rol todavía.")).toBeInTheDocument();
  });

  it("registers staff and asks for every field", async () => {
    let sent: unknown = null;
    open();
    server.use(
      http.post("*/api/communities/:id/staff", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({ person_id: "p8" }, { status: 201 });
      }),
    );
    await loaded();
    const user = userEvent.setup();
    const card = cardOf("Registrar personal");
    await user.click(within(card).getByRole("button", { name: "Registrar" }));
    expect(within(card).getByRole("alert")).toHaveTextContent("Completa todos los datos.");
    await user.type(within(card).getByLabelText("Nombre completo"), "Jorge Ramírez");
    await user.selectOptions(within(card).getByLabelText("Tipo de documento"), "CE");
    await user.type(within(card).getByLabelText("Número de documento"), "98765");
    await user.type(within(card).getByLabelText("Correo electrónico"), "jorge@correo.com");
    await user.click(within(card).getByRole("button", { name: "Registrar" }));
    expect(
      await within(card).findByText("Jorge Ramírez quedó registrada. Ahora asígnale un rol."),
    ).toBeInTheDocument();
    expect(sent).toEqual({
      full_name: "Jorge Ramírez",
      document_type: "CE",
      document_number: "98765",
      email: "jorge@correo.com",
    });
  });

  it.each([
    [409, "ya está registrado"],
    [429, "demasiados intentos"],
    [422, "Revisa el nombre"],
  ] as const)("explains a %i when registering staff", async (status, text) => {
    open();
    server.use(
      http.post("*/api/communities/:id/staff", () =>
        HttpResponse.json({ detail: "x" }, { status }),
      ),
    );
    await loaded();
    const user = userEvent.setup();
    const card = cardOf("Registrar personal");
    await user.type(within(card).getByLabelText("Nombre completo"), "Jorge Ramírez");
    await user.type(within(card).getByLabelText("Número de documento"), "98765");
    await user.type(within(card).getByLabelText("Correo electrónico"), "jorge@correo.com");
    await user.click(within(card).getByRole("button", { name: "Registrar" }));
    expect(await within(card).findByRole("alert")).toHaveTextContent(text);
  });

  it.each([
    [403, "No tienes permiso para ver los roles de este conjunto."],
    [404, "No encontramos este conjunto."],
    [401, "Tu sesión terminó."],
  ] as const)("shows a %i on the roles as its own message", async (status, text) => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers(CONFIGURER),
      http.get("*/api/communities/:id/roles", () => HttpResponse.json({ detail: "x" }, { status })),
      http.get("*/api/communities/:id/role-assignments", () => HttpResponse.json([])),
    );
    renderAt(PAGE);
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
  });

  it("offers a retry after a server failure", async () => {
    let fail = true;
    setAccessToken("token-1");
    server.use(
      ...communityHandlers(CONFIGURER),
      http.get("*/api/communities/:id/roles", () =>
        fail ? HttpResponse.json({ detail: "x" }, { status: 500 }) : HttpResponse.json([GUARD]),
      ),
      http.get("*/api/communities/:id/role-assignments", () => HttpResponse.json([])),
    );
    renderAt(PAGE);
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos cargar los roles.");
    fail = false;
    await userEvent.setup().click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("1 rol")).toBeInTheDocument();
  });
  it.each([
    ["a network failure", () => HttpResponse.error(), "No pudimos comunicarnos con el servidor"],
    ["a server error", () => HttpResponse.json({ detail: "x" }, { status: 500 }), "Algo salió mal"],
  ] as const)("says something plain on %s", async (_name, answer, text) => {
    open();
    server.use(http.post("*/api/communities/:id/staff", answer));
    await loaded();
    const user = userEvent.setup();
    const card = cardOf("Registrar personal");
    await user.type(within(card).getByLabelText("Nombre completo"), "Jorge Ramírez");
    await user.type(within(card).getByLabelText("Número de documento"), "98765");
    await user.type(within(card).getByLabelText("Correo electrónico"), "jorge@correo.com");
    await user.click(within(card).getByRole("button", { name: "Registrar" }));
    expect(await within(card).findByRole("alert")).toHaveTextContent(text);
  });

  it("sends an expired session to sign in from a form", async () => {
    open();
    server.use(
      http.post("*/api/communities/:id/staff", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    await loaded();
    const user = userEvent.setup();
    const card = cardOf("Registrar personal");
    await user.type(within(card).getByLabelText("Nombre completo"), "Jorge Ramírez");
    await user.type(within(card).getByLabelText("Número de documento"), "98765");
    await user.type(within(card).getByLabelText("Correo electrónico"), "jorge@correo.com");
    await user.click(within(card).getByRole("button", { name: "Registrar" }));
    expect(await within(card).findByRole("link", { name: "Ingresar" })).toBeInTheDocument();
  });

  it("shows the person picker's states: nobody found, forbidden and failed", async () => {
    open();
    server.use(
      http.get("*/api/communities/:id/people", ({ request }) => {
        const q = new URL(request.url).searchParams.get("q");
        return q === "zzz"
          ? HttpResponse.json({ items: [], total: 0, unlisted_household_members: 0 })
          : q === "403"
            ? HttpResponse.json({ detail: "x" }, { status: 403 })
            : HttpResponse.json({ detail: "x" }, { status: 500 });
      }),
    );
    await loaded();
    const user = userEvent.setup();
    const card = cardOf("Asignar un rol");
    const search = within(card).getByLabelText("Buscar por nombre");
    expect(within(card).getByText("Escribe parte del nombre para buscarla.")).toBeVisible();
    await user.type(search, "zzz");
    expect(await within(card).findByText("Nadie coincide con ese nombre.")).toBeVisible();
    await user.clear(search);
    await user.type(search, "403");
    expect(await within(card).findByText(/necesita el permiso de configurar/)).toBeVisible();
    await user.clear(search);
    await user.type(search, "boom");
    expect(await within(card).findByText(/No pudimos cargar las personas/)).toBeVisible();
  });
});
