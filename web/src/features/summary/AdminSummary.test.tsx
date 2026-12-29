import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import {
  COMMUNITY_ID,
  RULES,
  STANDING,
  communityHandlers,
  unitBody,
} from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import type { MyStanding } from "../../api/generated/model";
import { setAccessToken } from "../../auth/session";

const HOME = `/c/${COMMUNITY_ID}`;
const ADMIN: MyStanding = { ...STANDING, permissions: ["community.configure", "units.manage"] };
const UNITS_ONLY: MyStanding = { ...STANDING, permissions: ["units.manage"] };
const DAY_MS = 86_400_000;

/** Time for the answers that do arrive to be drawn, before saying that nothing changed. */
const settled = () => new Promise((resolve) => setTimeout(resolve, 100));
/** An answer that does not come. */
const never = () => new Promise<never>(() => undefined);

const ROLES = [
  { id: "admin", name: "Administrador", permissions: [], system: true },
  { id: "guard", name: "Portero", permissions: [], system: true },
];

function assignment(person: string, role_id: string, valid_until: string | null = null) {
  return {
    id: `as-${person}`,
    person_id: person,
    person_full_name: person,
    role_id,
    granted_by: "a0",
    granted_by_name: null,
    valid_from: "2026-01-01T05:00:00Z",
    valid_until,
  };
}

const LAURA = assignment("Laura Pérez", "admin");
const MARTA = assignment("Marta Ruiz", "guard", new Date(Date.now() + 2 * DAY_MS).toISOString());

const CHANGE = {
  id: "ch1",
  rule: "min_notice_days",
  previous_value: "15",
  new_value: "20",
  changed_by: "a0",
  by_platform: false,
  changed_at: "2026-12-19T15:00:00Z",
};

interface Community {
  units?: ReturnType<typeof unitBody>[];
  adults?: number;
  without?: number;
  unlisted?: number;
  assignments?: ReturnType<typeof assignment>[];
  changes?: (typeof CHANGE)[];
}

/** A community with everything in order, unless told otherwise. */
function answers(standing: MyStanding, community: Community = {}) {
  const {
    units = [unitBody("2", "504", "60.000000"), unitBody("2", "505", "40.000000")],
    adults = 412,
    without = 0,
    unlisted = 57,
    assignments = [LAURA],
    changes = [CHANGE],
  } = community;
  setAccessToken("token-1");
  server.use(
    ...communityHandlers(standing),
    http.get("*/api/communities/:id/units", () => HttpResponse.json(units)),
    http.get("*/api/communities/:id/rules", () => HttpResponse.json(RULES)),
    http.get("*/api/communities/:id/rules/changes", () => HttpResponse.json(changes)),
    http.get("*/api/communities/:id/people", ({ request }) =>
      HttpResponse.json({
        items: [],
        total: new URL(request.url).searchParams.get("with_account") === "false" ? without : adults,
        unlisted_household_members: unlisted,
      }),
    ),
    http.get("*/api/communities/:id/role-assignments", () => HttpResponse.json(assignments)),
    http.get("*/api/communities/:id/roles", () => HttpResponse.json(ROLES)),
  );
}

const title = (name: string) => screen.findByRole("heading", { level: 1, name });

/** The card of a matter, or the step of the setup, under this title. */
function row(name: string) {
  const item = screen.getByRole("heading", { level: 2, name }).closest("li");
  if (item === null) throw new Error(`"${name}" is not a row`);
  return within(item);
}

describe("the administrator's summary", () => {
  it("puts what waits on the administration first, one action per matter", async () => {
    answers(ADMIN, {
      units: [unitBody("2", "504", "96.420000")],
      without: 38,
      assignments: [LAURA, MARTA],
    });
    renderAt(HOME);
    expect(await title("3 asuntos por resolver")).toBeInTheDocument();
    expect(screen.getByText(/Primero, lo que frena una asamblea/)).toBeInTheDocument();

    const coefficients = row("Los coeficientes no suman 100 %");
    expect(coefficients.getByText("96,420000")).toBeInTheDocument();
    expect(
      coefficients.getByText(/Faltan 3,580000 %, y el conjunto tolera ±0,050 %/),
    ).toBeInTheDocument();
    expect(coefficients.getByRole("link", { name: "Revisar unidades" })).toHaveAttribute(
      "href",
      `${HOME}/unidades`,
    );

    const accounts = row("Personas sin cuenta");
    expect(accounts.getByText("38")).toBeInTheDocument();
    expect(accounts.getByText(/Son 38 de 412 adultos/)).toBeInTheDocument();
    expect(accounts.getByRole("link", { name: "Ver residentes" })).toHaveAttribute(
      "href",
      `${HOME}/residentes`,
    );

    const roles = row("Rol que termina en los próximos 7 días");
    expect(roles.getByText(/^Marta Ruiz, Portero, el /)).toBeInTheDocument();
    expect(roles.getByRole("link", { name: "Ver roles" })).toHaveAttribute("href", `${HOME}/roles`);
  });

  it("opens the first matter, and one at a time after that", async () => {
    answers(ADMIN, { units: [unitBody("2", "504", "96.420000")], without: 38 });
    renderAt(HOME);
    const coefficients = await screen.findByRole("button", {
      name: "Los coeficientes no suman 100 %",
    });
    const accounts = screen.getByRole("button", { name: "Personas sin cuenta" });
    const open = () => [coefficients, accounts].map((card) => card.getAttribute("aria-expanded"));
    expect(open()).toEqual(["true", "false"]);
    const user = userEvent.setup();
    await user.click(accounts);
    expect(open()).toEqual(["false", "true"]);
    await user.click(accounts);
    expect(open()).toEqual(["false", "false"]);
  });

  it("says what it looked at when there is nothing to solve", async () => {
    answers(ADMIN);
    renderAt(HOME);
    expect(await title("Nada por resolver")).toBeInTheDocument();
    expect(screen.getByText(/está dentro de la tolerancia/)).toBeInTheDocument();
    expect(screen.getByText("Todos los adultos registrados tienen cuenta.")).toBeInTheDocument();
    expect(screen.getByText(/Ningún rol termina/)).toBeInTheDocument();
  });

  it("counts a single matter in the singular", async () => {
    answers(ADMIN, { without: 1 });
    renderAt(HOME);
    expect(await title("1 asunto por resolver")).toBeInTheDocument();
    expect(screen.getByText(/Lo que pide tu atención/)).toBeInTheDocument();
    expect(row("Persona sin cuenta").getByText(/Es 1 de 412 adultos/)).toBeInTheDocument();
  });

  it("shows the community in figures and never calls anyone a minor", async () => {
    answers(ADMIN);
    renderAt(HOME);
    await title("Nada por resolver");
    const facts = within(screen.getByRole("region", { name: "Tu conjunto" }));
    const value = (term: string) => facts.getByText(term).nextElementSibling;
    expect(value("Unidades")).toHaveTextContent("2");
    expect(value("Adultos registrados")).toHaveTextContent("412");
    expect(value("Personas más del núcleo familiar")).toHaveTextContent("57");
    await waitFor(() =>
      expect(value("Último cambio de reglas")).toHaveTextContent("19 de diciembre de 2026"),
    );
    expect(facts.queryByText(/menor/i)).not.toBeInTheDocument();
  });

  it("says so when the rules never changed", async () => {
    answers(ADMIN, { changes: [] });
    renderAt(HOME);
    expect(await screen.findByText("Sin cambios")).toBeInTheDocument();
  });

  it("keeps the example cards in a closed group, tagged", async () => {
    answers(ADMIN);
    renderAt(HOME);
    const summary = await screen.findByText("Vista previa de lo que viene");
    const group = summary.closest("details");
    expect(group).not.toHaveAttribute("open");
    await userEvent.setup().click(summary);
    expect(group).toHaveAttribute("open");
    expect(screen.getAllByText("Ejemplo")).toHaveLength(2);
  });

  it("shows as many placeholders as the last time, until every check has answered", async () => {
    answers(ADMIN);
    const start = `mi-conjunto.start:${COMMUNITY_ID}`;
    localStorage.setItem(start, "matters:2");
    const { promise: held, resolve: release } = Promise.withResolvers<undefined>();
    server.use(
      http.get("*/api/communities/:id/roles", async () => {
        await held;
        return HttpResponse.json(ROLES);
      }),
    );
    const { container } = renderAt(HOME);
    expect(await title("Revisando tu conjunto")).toBeInTheDocument();
    expect(screen.getByText("Cargando el resumen del conjunto")).toBeInTheDocument();
    expect(container.querySelectorAll(".matters .matter")).toHaveLength(2);
    release(undefined);
    expect(await title("Nada por resolver")).toBeInTheDocument();
    // Nothing waits now: the next time it promises no card.
    expect(localStorage.getItem(start)).toBe("matters:0");
  });
});

describe("while an answer is still missing", () => {
  it.each([
    ["the rules", ADMIN, "rules"],
    ["the units, for who only manages them", UNITS_ONLY, "units"],
  ])("judges nothing without %s", async (_, standing, path) => {
    answers(standing);
    server.use(http.get(`*/api/communities/:id/${path}`, never));
    renderAt(HOME);
    await title("Revisando tu conjunto");
    await settled();
    expect(await title("Revisando tu conjunto")).toBeInTheDocument();
  });

  it("keeps the focus on the title while a failed check is read again", async () => {
    answers(ADMIN);
    server.use(
      http.get(
        "*/api/communities/:id/role-assignments",
        () => HttpResponse.json({ detail: "x" }, { status: 403 }),
        { once: true },
      ),
      http.get("*/api/communities/:id/role-assignments", never),
    );
    renderAt(HOME);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Reintentar" }));
    expect(await title("Revisando tu conjunto")).toHaveFocus();
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });
});

describe("what could not be checked", () => {
  it("never calls it solved: it is a row of its own, and trying again settles it", async () => {
    answers(ADMIN, { without: 38 });
    let attempts = 0;
    server.use(
      http.get("*/api/communities/:id/role-assignments", () => {
        attempts += 1;
        return attempts === 1
          ? HttpResponse.json({ detail: "boom" }, { status: 500 })
          : HttpResponse.json([LAURA]);
      }),
    );
    renderAt(HOME);
    expect(await title("1 asunto por resolver")).toBeInTheDocument();
    expect(screen.getByText(/Hay algo más que no pudimos revisar/)).toBeInTheDocument();
    await userEvent
      .setup()
      .click(row("No pudimos revisar los roles").getByRole("button", { name: "Reintentar" }));
    await waitFor(() =>
      expect(screen.queryByText("No pudimos revisar los roles")).not.toBeInTheDocument(),
    );
    // The button is gone with its row: the focus goes to the title, not to nowhere.
    expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
  });

  it.each([403, 404, 422, 500])("says nothing is known when all answer %i", async (status) => {
    answers(ADMIN);
    const refuse = () => HttpResponse.json({ detail: "x" }, { status });
    server.use(
      http.get("*/api/communities/:id/units", refuse),
      http.get("*/api/communities/:id/people", refuse),
      http.get("*/api/communities/:id/roles", refuse),
      http.get("*/api/communities/:id/rules/changes", refuse),
    );
    renderAt(HOME);
    expect(await title("No pudimos revisar todo el conjunto")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Reintentar" })).toHaveLength(3);
    expect(screen.getByText(/No pudimos cargar las unidades/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Abrir unidad" })).toBeDisabled();
    expect(await screen.findAllByText("No disponible")).toHaveLength(4);
  });

  it("offers to sign in when the session is over", async () => {
    answers(ADMIN);
    server.use(
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "No session" }, { status: 401 }),
      ),
      http.get("*/api/communities/:id/people", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    renderAt(HOME);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Tu sesión terminó.");
    expect(within(alert).getByRole("link", { name: "Ingresar" })).toHaveAttribute(
      "href",
      "/ingresar",
    );
  });

  it("says when a coefficient cannot be read", async () => {
    answers(ADMIN, { units: [unitBody("1", "101", "no-es-un-número")] });
    renderAt(HOME);
    await title("1 asunto por resolver");
    expect(
      row("No pudimos calcular el total de coeficientes").getByRole("link", {
        name: "Revisar unidades",
      }),
    ).toBeInTheDocument();
  });
});

describe("what each permission sees", () => {
  it("tells the total to who only manages units, without judging it", async () => {
    answers(UNITS_ONLY, {
      units: [unitBody("1", "101", "99.990000")],
    });
    renderAt(HOME);
    await title("1 asunto por resolver");
    expect(
      screen.getByText(/Faltan 0,010000 %\. Quien configura el conjunto puede ver/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/no se puede abrir una asamblea/)).not.toBeInTheDocument();
    expect(screen.queryByText("Adultos registrados")).not.toBeInTheDocument();
  });

  it("calls an exact 100 % solved for them", async () => {
    answers(UNITS_ONLY);
    renderAt(HOME);
    await title("Nada por resolver");
    expect(screen.getByText("Los coeficientes suman 100 %.")).toBeInTheDocument();
  });

  it("offers no unit screens to who only configures the community", async () => {
    answers({ ...STANDING, permissions: ["community.configure"] }, { without: 2 });
    const asked: string[] = [];
    server.use(
      http.get("*/api/communities/:id/units", () => {
        asked.push("units");
        return HttpResponse.json({ detail: "x" }, { status: 403 });
      }),
    );
    renderAt(HOME);
    await title("1 asunto por resolver");
    expect(asked).toEqual([]);
    expect(screen.queryByRole("link", { name: "Ver residentes" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Ir a una unidad" })).not.toBeInTheDocument();
  });

  it("invites the platform to look, never to change, once the community runs itself", async () => {
    answers(
      { ...ADMIN, person_id: null, is_platform_administrator: true, read_only: true },
      { units: [unitBody("2", "504", "96.420000")] },
    );
    renderAt(HOME);
    await title("1 asunto por resolver");
    expect(screen.getByRole("link", { name: "Ver unidades" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Revisar unidades" })).not.toBeInTheDocument();
  });
});

describe("a community just created", () => {
  it("offers the steps in order, and no owners before there are units", async () => {
    answers(ADMIN, { units: [], adults: 1, unlisted: 0 });
    renderAt(HOME);
    expect(await title("Deja listo tu conjunto")).toBeInTheDocument();
    expect(
      row("Carga las unidades").getByRole("link", { name: "Cargar unidades" }),
    ).toHaveAttribute("href", `${HOME}/unidades`);
    expect(row("Registra a los propietarios").queryByRole("link")).not.toBeInTheDocument();
    expect(
      row("Da un rol a tu personal").getByRole("link", { name: "Asignar rol" }),
    ).toHaveAttribute("href", `${HOME}/roles`);
    expect(screen.getByRole("link", { name: "Revisar las reglas" })).toHaveAttribute(
      "href",
      `${HOME}/reglas`,
    );
    expect(screen.queryByRole("region", { name: "Tu conjunto" })).not.toBeInTheDocument();
  });

  it("opens the second step once the units are loaded and nobody lives there yet", async () => {
    answers(ADMIN, { adults: 1, unlisted: 0 });
    renderAt(HOME);
    await title("Deja listo tu conjunto");
    expect(screen.getByText(/Siguen los propietarios/)).toBeInTheDocument();
    expect(row("Carga las unidades").getByText("Hecho: 2 unidades cargadas.")).toBeInTheDocument();
    expect(
      row("Registra a los propietarios").getByRole("link", { name: "Registrar propietarios" }),
    ).toHaveAttribute("href", `${HOME}/residentes`);
  });

  it("asks for the missing coefficients before the owners", async () => {
    answers(ADMIN, { units: [unitBody("2", "504", "60.000000")], adults: 1, unlisted: 0 });
    renderAt(HOME);
    expect(await title("1 asunto por resolver")).toBeInTheDocument();
    expect(row("Los coeficientes no suman 100 %")).toBeTruthy();
  });

  it("only shows the way to the platform in read-only", async () => {
    answers(
      { ...ADMIN, person_id: null, is_platform_administrator: true, read_only: true },
      { units: [] },
    );
    renderAt(HOME);
    await title("Deja listo tu conjunto");
    expect(screen.queryByRole("link", { name: "Cargar unidades" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver roles" })).toBeInTheDocument();
  });

  it("leaves out what only the configuration may do", async () => {
    answers({ ...STANDING, permissions: ["units.manage"] }, { units: [] });
    renderAt(HOME);
    await title("Deja listo tu conjunto");
    expect(screen.queryByText("Da un rol a tu personal")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Revisar las reglas" })).not.toBeInTheDocument();
  });
});

describe("the way to a unit", () => {
  it("asks for both parts, says when there is no such unit and opens the one there is", async () => {
    answers(ADMIN);
    const { router } = renderAt(HOME);
    await title("Nada por resolver");
    const user = userEvent.setup();
    const finder = within(screen.getByRole("region", { name: "Ir a una unidad" }));
    const open = finder.getByRole("button", { name: "Abrir unidad" });
    await user.type(finder.getByLabelText("Torre"), "2");
    await user.click(open);
    expect(finder.getByText("Escribe la torre y el número.")).toBeInTheDocument();

    await user.type(finder.getByLabelText("Número"), "999");
    expect(finder.queryByText("Escribe la torre y el número.")).not.toBeInTheDocument();
    await user.click(open);
    expect(finder.getByText(/No hay una unidad 999 en la torre 2/)).toBeInTheDocument();

    await user.clear(finder.getByLabelText("Número"));
    await user.type(finder.getByLabelText("Número"), "504{Enter}");
    await waitFor(() =>
      expect(router.state.location.pathname).toBe(
        `${HOME}/unidades/${unitBody("2", "504", "1").id}`,
      ),
    );
  });
});
