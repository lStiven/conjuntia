import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { COMMUNITY_ID, STANDING, communityHandlers, unitBody } from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import type { MyStanding } from "../../api/generated/model";
import { ApiError, NetworkError } from "../../api/client";
import { setAccessToken } from "../../auth/session";
import { bogotaDay, initials, leaseLastDay, longDay, shortDay } from "./format";
import { describeProblem, statusOf } from "./problem";

const PAGE = `/c/${COMMUNITY_ID}/residentes`;
const MANAGER: MyStanding = { ...STANDING, permissions: ["units.manage"] };
const CONFIGURER: MyStanding = {
  ...STANDING,
  permissions: ["units.manage", "community.configure"],
};
const UNIT = unitBody("2", "504", "0.412000");

function person(id: string, name: string, hasAccount: boolean) {
  return { id, full_name: name, has_account: hasAccount };
}

function open(standing: MyStanding = MANAGER, units: unknown[] = [UNIT]) {
  setAccessToken("token-1");
  server.use(
    ...communityHandlers(standing),
    http.get("*/api/communities/:id/units", () => HttpResponse.json(units)),
    http.get("*/api/communities/:id/units/:unit", () => HttpResponse.json(UNIT)),
    http.get("*/api/communities/:id/units/:unit/relations", () => HttpResponse.json([])),
    http.get("*/api/communities/:id/units/:unit/coefficient-changes", () => HttpResponse.json([])),
  );
  return renderAt(PAGE);
}

describe("residents screen", () => {
  it("finds a unit by tower and number, ignoring case and edges, and opens it", async () => {
    open();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Torre"), " 2 ");
    await user.type(screen.getByLabelText("Número"), "504");
    await user.click(screen.getByRole("button", { name: "Ver personas de la unidad" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Torre 2, apto 504" }),
    ).toBeInTheDocument();
  });

  it("says when no unit has that tower and number", async () => {
    open();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Torre"), "9");
    await user.type(screen.getByLabelText("Número"), "999");
    await user.click(screen.getByRole("button", { name: "Ver personas de la unidad" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No hay una unidad con esa torre y número.",
    );
    await user.type(screen.getByLabelText("Número"), "1");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("sends the person to load units when there are none", async () => {
    open(MANAGER, []);
    expect(await screen.findByText(/Todavía no hay unidades/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ir a Unidades" })).toHaveAttribute(
      "href",
      `/c/${COMMUNITY_ID}/unidades`,
    );
  });

  it("does not show the directory to someone who cannot configure the community", async () => {
    open();
    await screen.findByLabelText("Torre");
    expect(
      screen.queryByRole("heading", { name: "Personas del conjunto" }),
    ).not.toBeInTheDocument();
  });

  it("says a failed unit list could not be loaded", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers(MANAGER),
      http.get("*/api/communities/:id/units", () =>
        HttpResponse.json({ detail: "x" }, { status: 500 }),
      ),
    );
    renderAt(PAGE);
    expect(
      await screen.findByText("No pudimos cargar las unidades. Inténtalo de nuevo."),
    ).toBeVisible();
  });

  it("says a forbidden unit list is forbidden", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers(MANAGER),
      http.get("*/api/communities/:id/units", () =>
        HttpResponse.json({ detail: "x" }, { status: 403 }),
      ),
    );
    renderAt(PAGE);
    expect(await screen.findByText("No tienes permiso para ver esto.")).toBeVisible();
  });
});

function directory(items = [person("p1", "Ana Beltrán", true), person("p2", "Luis Mora", false)]) {
  const seen: URLSearchParams[] = [];
  open(CONFIGURER);
  server.use(
    http.get("*/api/communities/:id/people", ({ request }) => {
      seen.push(new URL(request.url).searchParams);
      return HttpResponse.json({ items, total: 45, unlisted_household_members: 3 });
    }),
  );
  return seen;
}

describe("people directory", () => {
  it("lists adults with their account state and counts the minors it does not name", async () => {
    directory();
    const table = await screen.findByRole("table", { name: "Personas del conjunto" });
    expect(within(table).getByText("Ana Beltrán")).toBeInTheDocument();
    expect(within(table).getByText("Luis Mora")).toBeInTheDocument();
    expect(screen.getByText("45 personas")).toBeInTheDocument();
    expect(
      screen.getByText("3 menores de edad registrados no aparecen en esta lista."),
    ).toBeVisible();
    expect(screen.getByText("1 a 20 de 45")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /Reenviar invitación/ })).toHaveLength(1);
  });

  it("searches by name, filters by account and pages, always from the first page", async () => {
    const seen = directory();
    const user = userEvent.setup();
    await screen.findByRole("table");
    await user.click(screen.getByRole("button", { name: "Siguiente" }));
    await screen.findByText("21 a 40 de 45");
    expect(seen.at(-1)?.get("offset")).toBe("20");
    await user.click(screen.getByRole("button", { name: "Anterior" }));
    await screen.findByText("1 a 20 de 45");
    await user.type(screen.getByLabelText("Buscar por nombre"), "Ana");
    await screen.findByText("1 a 20 de 45");
    await user.click(screen.getByLabelText("Sin cuenta"));
    await screen.findByText("1 a 20 de 45");
    const last = seen.at(-1);
    expect(last?.get("q")).toBe("Ana");
    expect(last?.get("with_account")).toBe("false");
    expect(last?.get("offset")).toBe("0");
    await user.click(screen.getByLabelText("Con cuenta"));
    await screen.findByText("1 a 20 de 45");
    expect(seen.at(-1)?.get("with_account")).toBe("true");
  });

  it("says when nobody matches", async () => {
    open(CONFIGURER);
    server.use(
      http.get("*/api/communities/:id/people", () =>
        HttpResponse.json({ items: [], total: 0, unlisted_household_members: 0 }),
      ),
    );
    expect(await screen.findByText("No hay personas que coincidan.")).toBeInTheDocument();
  });

  it("resends an invitation and tells what happened", async () => {
    directory();
    server.use(
      http.post("*/api/communities/:id/people/:person/invitation", () =>
        HttpResponse.json({ outcome: "invited" }),
      ),
    );
    await userEvent
      .setup()
      .click(await screen.findByRole("button", { name: "Reenviar invitación: Luis Mora" }));
    expect(await screen.findByText("Le enviamos la invitación otra vez.")).toBeInTheDocument();
  });

  it("tells when the resend linked an existing account", async () => {
    directory();
    server.use(
      http.post("*/api/communities/:id/people/:person/invitation", () =>
        HttpResponse.json({ outcome: "linked" }),
      ),
    );
    await userEvent
      .setup()
      .click(await screen.findByRole("button", { name: "Reenviar invitación: Luis Mora" }));
    expect(await screen.findByText(/ya tenía cuenta/)).toBeInTheDocument();
  });

  it("explains a refused resend", async () => {
    directory();
    server.use(
      http.post("*/api/communities/:id/people/:person/invitation", () =>
        HttpResponse.json({ detail: "x" }, { status: 422 }),
      ),
    );
    await userEvent
      .setup()
      .click(await screen.findByRole("button", { name: "Reenviar invitación: Luis Mora" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("no tiene un correo registrado");
  });

  it("offers a retry when the directory fails", async () => {
    let fail = true;
    open(CONFIGURER);
    server.use(
      http.get("*/api/communities/:id/people", () =>
        fail
          ? HttpResponse.json({ detail: "x" }, { status: 500 })
          : HttpResponse.json({ items: [], total: 0, unlisted_household_members: 0 }),
      ),
    );
    expect(
      await screen.findByText("No pudimos cargar las personas. Inténtalo de nuevo."),
    ).toBeVisible();
    fail = false;
    await userEvent.setup().click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("No hay personas que coincidan.")).toBeInTheDocument();
  });
});

const answer = (status: number) => new ApiError(status, null, new Headers());

describe("people helpers", () => {
  it("writes days in the community's zone", () => {
    expect(longDay("2021-03-12T04:30:00Z")).toBe("11 de marzo de 2021");
    expect(shortDay("2026-02-01T05:00:00Z")).toBe("1 de feb de 2026");
    expect(bogotaDay(new Date("2026-03-01T03:00:00Z"))).toBe("2026-02-28");
    expect(leaseLastDay("2027-02-01T05:00:00Z")).toBe("2027-01-31");
  });

  it("takes at most two initials", () => {
    expect(initials("Carlos Andrés Gómez")).toBe("CA");
    expect(initials("  ana ")).toBe("A");
    expect(initials("")).toBe("");
  });

  it("maps every answer to Spanish and flags the ended session", () => {
    expect(describeProblem(answer(401), "load")).toMatchObject({ signInInstead: true });
    expect(describeProblem(answer(403), "close").message).toContain("No tienes permiso");
    expect(describeProblem(answer(404), "close").message).toContain("ya no existe");
    expect(describeProblem(answer(409), "register").message).toContain("No se pudo registrar");
    expect(describeProblem(answer(422), "lease").message).toContain("fecha");
    expect(describeProblem(answer(429), "load").message).toContain("demasiados intentos");
    expect(describeProblem(answer(500), "load").message).toContain("Algo salió mal");
    expect(describeProblem(new NetworkError(new Error("offline")), "load").message).toContain(
      "conexión",
    );
    expect(describeProblem(new Error("x"), "load").message).toContain("Algo salió mal");
    expect(statusOf(answer(418))).toBe(418);
    expect(statusOf(new Error("x"))).toBeNull();
  });
});
