import { screen, waitFor, within } from "@testing-library/react";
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

/** The lists are there: the main action is on only once the roles and assignments arrived. */
async function loaded() {
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Asignar rol" })).toBeEnabled();
  });
}

const dialog = () => screen.getByRole("dialog");

async function openPanel(user: ReturnType<typeof userEvent.setup>, name: string | RegExp) {
  await user.click(screen.getByRole("button", { name }));
  return within(dialog());
}

async function openRoles(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("tab", { name: /^Roles/ }));
}

function peopleHandler() {
  return http.get("*/api/communities/:id/people", () =>
    HttpResponse.json({ items: [JORGE], total: 1, unlisted_household_members: 0 }),
  );
}

async function fillStaff(user: ReturnType<typeof userEvent.setup>) {
  const panel = within(dialog());
  await user.type(panel.getByLabelText("Nombre completo"), "Jorge Ramírez");
  await user.type(panel.getByLabelText("Número de documento"), "98765");
  await user.type(panel.getByLabelText("Correo electrónico"), "jorge@correo.com");
}

describe("roles screen", () => {
  it("lists who holds a role, with the date once and the end only when there is one", async () => {
    open();
    await loaded();
    expect(screen.getByRole("tab", { name: "Personas 2" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(screen.getByRole("tab", { name: "Roles 3" })).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Asignaciones de roles" });
    expect(within(table).getByText("Asignado por la plataforma")).toBeInTheDocument();
    expect(within(table).getByText("Asignado por Laura Pérez")).toBeInTheDocument();
    expect(within(table).getByText("Administrador")).toBeInTheDocument();
    expect(within(table).queryByText("Sin fecha de fin")).not.toBeInTheDocument();
    // The stored end is the next local midnight: the last day is the day before.
    expect(within(table).getByText(/Hasta .*30 de mar de 2027/)).toBeInTheDocument();
    expect(within(table).getAllByText(/^Desde /)).toHaveLength(2);
  });

  it("shows the roles in rows: permissions in a line, how many people, and one action", async () => {
    open();
    await loaded();
    const user = userEvent.setup();
    await openRoles(user);
    const table = screen.getByRole("table", { name: "Roles y sus permisos" });
    expect(
      within(table).getByText("Configurar, Unidades y personas, Portería"),
    ).toBeInTheDocument();
    expect(within(table).getAllByText("Del sistema")).toHaveLength(2);
    expect(within(table).getAllByText("1 persona")).toHaveLength(2);
    expect(within(table).getByText("Nadie todavía")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ver el rol Administrador" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Editar el rol Consejo" })).toBeInTheDocument();
  });

  it("says every permission with one phrase for a role that has them all", async () => {
    open({
      roles: [
        {
          ...ADMIN,
          permissions: [
            "community.configure",
            "units.manage",
            "events.convene",
            "reservations.approve",
            "service_requests.handle",
            "gatehouse.operate",
          ],
        },
      ],
      assignments: [],
    });
    await loaded();
    await openRoles(userEvent.setup());
    expect(screen.getByText("Todos los permisos")).toBeInTheDocument();
  });

  it("moves between the tabs with the arrow keys", async () => {
    open();
    await loaded();
    const user = userEvent.setup();
    screen.getByRole("tab", { name: /^Personas/ }).focus();
    await user.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: /^Roles/ })).toHaveFocus();
    expect(screen.getByRole("tab", { name: /^Roles/ })).toHaveAttribute("aria-selected", "true");
    await user.keyboard("{ArrowLeft}");
    expect(screen.getByRole("tab", { name: /^Personas/ })).toHaveAttribute("aria-selected", "true");
  });

  it("opens a system role to read, never to edit, and gives the focus back", async () => {
    open();
    await loaded();
    const user = userEvent.setup();
    await openRoles(user);
    const opener = screen.getByRole("button", { name: "Ver el rol Portero" });
    await user.click(opener);
    const panel = within(dialog());
    expect(panel.getByRole("heading", { name: "Portero" })).toBeInTheDocument();
    expect(panel.getByText("Es un rol del sistema: sus permisos no se editan.")).toBeVisible();
    expect(panel.getByText("Operar la portería")).toBeInTheDocument();
    expect(panel.queryByRole("button", { name: "Guardar permisos" })).not.toBeInTheDocument();
    await user.click(panel.getAllByRole("button", { name: "Cerrar" })[1] ?? opener);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
  });

  it("closes the floating card with Escape, and keeps the focus inside while it is open", async () => {
    open();
    await loaded();
    const user = userEvent.setup();
    const opener = screen.getByRole("button", { name: "Asignar rol" });
    await user.click(opener);
    const panel = within(dialog());
    expect(dialog().contains(document.activeElement)).toBe(true);
    // Tab past the last control wraps to the first, and Shift+Tab back.
    const last = panel.getByRole("button", { name: "Asignar rol" });
    last.focus();
    await user.tab();
    expect(dialog().contains(document.activeElement)).toBe(true);
    await user.tab({ shift: true });
    expect(dialog().contains(document.activeElement)).toBe(true);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
  });

  it("closes the card from the scrim and from Cancelar", async () => {
    open();
    await loaded();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Asignar rol" }));
    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Asignar rol" }));
    const [scrim] = screen.getAllByRole("button", { name: "Cerrar" });
    if (scrim === undefined) {
      throw new Error("No scrim");
    }
    await user.click(scrim);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("creates a role with a name and permissions, and shows it settled in the list", async () => {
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
    await openRoles(user);
    const panel = await openPanel(user, "Crear rol");
    await user.click(panel.getByRole("button", { name: "Crear rol" }));
    expect(panel.getByRole("alert")).toHaveTextContent(
      "Escribe el nombre y elige al menos un permiso.",
    );
    await user.type(panel.getByLabelText(/Nombre del rol/), "Convivencia");
    await user.click(panel.getByLabelText("Atender solicitudes"));
    await user.click(panel.getByRole("button", { name: "Crear rol" }));
    expect(await screen.findByText("Creaste el rol «Convivencia».")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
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
    await openRoles(user);
    const panel = await openPanel(user, "Crear rol");
    await user.type(panel.getByLabelText(/Nombre del rol/), "Convivencia");
    await user.click(panel.getByLabelText("Operar la portería"));
    await user.click(panel.getByRole("button", { name: "Crear rol" }));
    expect(await panel.findByRole("alert")).toHaveTextContent(text);
  });

  it("edits a custom role's permissions, says they apply at once and shows its history", async () => {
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
    await openRoles(user);
    const panel = await openPanel(user, "Editar el rol Consejo");
    expect(panel.getByText(/valen desde ya/)).toBeInTheDocument();
    expect(
      await panel.findByText(
        "Laura Pérez cambió los permisos de «Aprobar reservas» a «Aprobar reservas, Atender solicitudes».",
      ),
    ).toBeInTheDocument();
    await user.click(panel.getByLabelText("Atender solicitudes"));
    await user.click(panel.getByRole("button", { name: "Guardar permisos" }));
    expect(await screen.findByText("Los permisos quedaron guardados.")).toBeInTheDocument();
    expect(sent).toEqual({ permissions: ["reservations.approve"] });
  });

  it("refuses to save a role with no permission", async () => {
    open();
    await loaded();
    const user = userEvent.setup();
    await openRoles(user);
    const panel = await openPanel(user, "Editar el rol Consejo");
    await user.click(panel.getByLabelText("Aprobar reservas"));
    await user.click(panel.getByLabelText("Atender solicitudes"));
    await user.click(panel.getByRole("button", { name: "Guardar permisos" }));
    expect(panel.getByRole("alert")).toHaveTextContent("Elige al menos un permiso.");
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
    await openRoles(user);
    const panel = await openPanel(user, "Editar el rol Consejo");
    await user.click(panel.getByRole("button", { name: "Guardar permisos" }));
    expect(await panel.findByText(/No puedes editar este rol/)).toBeInTheDocument();
  });

  it("says a role was never edited", async () => {
    open({ changes: [] });
    await loaded();
    const user = userEvent.setup();
    await openRoles(user);
    await openPanel(user, "Editar el rol Consejo");
    expect(await screen.findByText("Este rol nunca se ha editado.")).toBeInTheDocument();
  });

  it("names someone from the administration when a change has no name", async () => {
    open({ changes: [{ ...CHANGE, changed_by_name: null, previous_permissions: [] }] });
    await loaded();
    const user = userEvent.setup();
    await openRoles(user);
    await openPanel(user, "Editar el rol Consejo");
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
    const user = userEvent.setup();
    await openRoles(user);
    await openPanel(user, "Editar el rol Consejo");
    expect(await screen.findByText("Ese rol ya no existe.")).toBeInTheDocument();
  });

  it("assigns a role: who, which role, until when", async () => {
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
    const panel = await openPanel(user, "Asignar rol");
    await user.click(panel.getByRole("button", { name: "Asignar rol" }));
    expect(panel.getByRole("alert")).toHaveTextContent("Elige una persona y un rol.");
    await user.type(panel.getByLabelText("Buscar por nombre"), "Jor");
    await user.selectOptions(await panel.findByLabelText("Persona registrada"), "p5");
    await user.click(panel.getByLabelText("Portero"));
    await user.type(panel.getByLabelText(/Hasta cuándo/), "2027-12-31");
    await user.click(panel.getByRole("button", { name: "Asignar rol" }));
    expect(
      await screen.findByText("Jorge Ramírez ahora tiene el rol «Portero»."),
    ).toBeInTheDocument();
    expect(sent).toEqual({ person_id: "p5", role_id: "role-guard", until: "2027-12-31" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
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
    const panel = await openPanel(user, "Asignar rol");
    await user.type(panel.getByLabelText("Buscar por nombre"), "Jor");
    await user.selectOptions(await panel.findByLabelText("Persona registrada"), "p5");
    await user.click(panel.getByLabelText("Portero"));
    await user.click(panel.getByRole("button", { name: "Asignar rol" }));
    expect(await panel.findByRole("alert")).toHaveTextContent("ya tiene ese rol");
  });

  it("offers staff registration inside the assign card, and the focus still goes back", async () => {
    open();
    await loaded();
    const user = userEvent.setup();
    const opener = screen.getByRole("button", { name: "Asignar rol" });
    await user.click(opener);
    await user.click(
      screen.getByRole("button", { name: "¿No está en la lista? Registrar personal" }),
    );
    expect(
      within(dialog()).getByRole("heading", { name: "Registrar personal" }),
    ).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(opener).toHaveFocus();
  });

  it("ends an assignment only after the confirmation, and the row leaves", async () => {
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
    const name = "Terminar el rol de Marta Quintero";
    await user.click(screen.getByRole("button", { name }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "¿Terminar el rol «Consejo» de Marta Quintero?",
    );
    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(ended).toBe(0);
    await user.click(screen.getByRole("button", { name }));
    server.use(
      http.get("*/api/communities/:id/role-assignments", () => HttpResponse.json([LAURA])),
    );
    await user.click(screen.getByRole("button", { name: "Sí, terminar" }));
    expect(await screen.findByText("El rol de Marta Quintero terminó.")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    });
    expect(ended).toBe(1);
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
    await user.click(screen.getByRole("button", { name: "Terminar el rol de Laura Pérez" }));
    await user.click(screen.getByRole("button", { name: "Sí, terminar" }));
    expect(await screen.findByText(/al menos un administrador/)).toBeInTheDocument();
  });

  it("says nobody holds a role yet", async () => {
    open({ assignments: [] });
    await loaded();
    expect(await screen.findByText("Nadie tiene un rol todavía")).toBeInTheDocument();
    expect(screen.getByText("Asigna el primero con «Asignar rol».")).toBeInTheDocument();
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
    await user.click(screen.getByRole("button", { name: "Asignar rol" }));
    await user.click(
      screen.getByRole("button", { name: "¿No está en la lista? Registrar personal" }),
    );
    const panel = within(dialog());
    await user.click(panel.getByRole("button", { name: "Registrar" }));
    expect(panel.getByRole("alert")).toHaveTextContent("Completa todos los datos.");
    await user.type(panel.getByLabelText("Nombre completo"), "Jorge Ramírez");
    await user.selectOptions(panel.getByLabelText("Tipo de documento"), "CE");
    await user.type(panel.getByLabelText("Número de documento"), "98765");
    await user.type(panel.getByLabelText("Correo electrónico"), "jorge@correo.com");
    await user.click(panel.getByRole("button", { name: "Registrar" }));
    expect(
      // Only a person with an account holds a role: whoever was just invited has to wait.
      await screen.findByText(
        "Registraste a Jorge Ramírez. Podrás asignarle un rol cuando tenga cuenta: si aún no la tiene, le llega una invitación al correo.",
      ),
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
    [500, "Algo salió mal"],
  ] as const)("explains a %i when registering staff", async (status, text) => {
    open();
    server.use(
      http.post("*/api/communities/:id/staff", () =>
        HttpResponse.json({ detail: "x" }, { status }),
      ),
    );
    await loaded();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Asignar rol" }));
    await user.click(
      screen.getByRole("button", { name: "¿No está en la lista? Registrar personal" }),
    );
    const panel = within(dialog());
    await fillStaff(user);
    await user.click(panel.getByRole("button", { name: "Registrar" }));
    expect(await panel.findByRole("alert")).toHaveTextContent(text);
  });

  it("says something plain on a network failure, and sends an expired session to sign in", async () => {
    open();
    let expired = false;
    server.use(
      http.post("*/api/communities/:id/staff", () =>
        expired ? HttpResponse.json({ detail: "x" }, { status: 401 }) : HttpResponse.error(),
      ),
    );
    await loaded();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Asignar rol" }));
    await user.click(
      screen.getByRole("button", { name: "¿No está en la lista? Registrar personal" }),
    );
    const panel = within(dialog());
    await fillStaff(user);
    await user.click(panel.getByRole("button", { name: "Registrar" }));
    expect(await panel.findByRole("alert")).toHaveTextContent(
      "No pudimos comunicarnos con el servidor",
    );
    expired = true;
    await user.click(panel.getByRole("button", { name: "Registrar" }));
    expect(await panel.findByRole("link", { name: "Ingresar" })).toBeInTheDocument();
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
    expect(await screen.findByRole("tab", { name: "Roles 1" })).toBeInTheDocument();
  });

  it("draws the list while it loads, with the real headers, and keeps the main action off", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers(CONFIGURER),
      http.get("*/api/communities/:id/roles", async () => {
        await new Promise((resolve) => setTimeout(resolve, 50));
        return HttpResponse.json([ADMIN]);
      }),
      http.get("*/api/communities/:id/role-assignments", () => HttpResponse.json([])),
    );
    renderAt(PAGE);
    expect(await screen.findByText("Cargando los roles…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Asignar rol" })).toBeDisabled();
    expect(await screen.findByText("Nadie tiene un rol todavía")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Asignar rol" })).toBeEnabled();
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
    const panel = await openPanel(user, "Asignar rol");
    const search = panel.getByLabelText("Buscar por nombre");
    expect(panel.getByText("Escribe parte del nombre para buscarla.")).toBeVisible();
    await user.type(search, "zzz");
    expect(await panel.findByText(/^Nadie con cuenta coincide con ese nombre/)).toBeVisible();
    await user.clear(search);
    await user.type(search, "403");
    expect(await panel.findByText(/necesita el permiso de configurar/)).toBeVisible();
    await user.clear(search);
    await user.type(search, "boom");
    expect(await panel.findByText(/No pudimos cargar las personas/)).toBeVisible();
  });
});
