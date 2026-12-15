import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import {
  COMMUNITY_ID,
  OTHER_COMMUNITY_ID,
  PERSON_ID,
  RULES,
  STANDING,
  communityBody,
  communityHandlers,
  unitBody,
} from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import type { MyStanding } from "../../api/generated/model";
import { setAccessToken } from "../../auth/session";
import { lastCommunity } from "./lastCommunity";

const HOME = `/c/${COMMUNITY_ID}`;

describe("community shell and start", () => {
  it("keeps the community behind a session", async () => {
    server.use(
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "No session" }, { status: 401 }),
      ),
    );
    renderAt(HOME);
    expect(
      await screen.findByRole("heading", { name: "Ingresar a Mi Conjunto" }),
    ).toBeInTheDocument();
  });

  it("names the community in the header, with the way to another one", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers());
    renderAt(HOME);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Torres del Parque" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cerrar sesión" })).toBeInTheDocument();
  });

  it("says who you are, and a lone community is a name, not a control", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers({ ...STANDING, permissions: ["community.configure"] }));
    renderAt(HOME);
    expect(await screen.findByText("Administración del conjunto", { selector: "p" })).toBeVisible();
    // Nothing that looks like a button and is not one, and no repeated link to the start.
    expect(screen.queryByRole("button", { name: /Torres del Parque/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Tus conjuntos" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Inicio del conjunto" })).not.toBeInTheDocument();
  });

  it.each([
    [
      { ...STANDING, person_id: null, is_platform_administrator: true },
      "Administración de la plataforma",
    ],
    [{ ...STANDING, permissions: ["gatehouse.operate"] }, "Personal del conjunto"],
    [
      { ...STANDING, relations: [{ unit_id: "u1", tower: "2", number: "504", kind: "owner" }] },
      "Propietario o propietaria · Torre 2, apartamento 504",
    ],
    [
      { ...STANDING, relations: [{ unit_id: "u1", tower: "A", number: "101", kind: "tenant" }] },
      "Arrendatario o arrendataria · Torre A, apartamento 101",
    ],
    [
      { ...STANDING, relations: [{ unit_id: "u1", tower: "A", number: "101", kind: "household" }] },
      "Núcleo familiar · Torre A, apartamento 101",
    ],
    [STANDING, "Personal del conjunto"],
  ] satisfies [MyStanding, string][])("states the role of %#", async (standing, line) => {
    setAccessToken("token-1");
    server.use(...communityHandlers(standing));
    renderAt(HOME);
    expect(await screen.findByText(line, { selector: "p" })).toBeInTheDocument();
  });

  it("gives a platform administrator the way back to the platform panel", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers({ ...STANDING, person_id: null, is_platform_administrator: true }),
    );
    renderAt(HOME);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /Torres del Parque/ }));
    expect(screen.getByRole("link", { name: "Volver al panel de la plataforma" })).toHaveAttribute(
      "href",
      "/plataforma",
    );
  });

  it("closes the list with Escape, giving the focus back, and by clicking outside", async () => {
    setAccessToken("token-1");
    server.use(
      http.get("*/api/me/communities", () =>
        HttpResponse.json({
          communities: [
            { community_id: COMMUNITY_ID, name: "Torres del Parque", person_id: PERSON_ID },
            { community_id: OTHER_COMMUNITY_ID, name: "Pinos", person_id: PERSON_ID },
          ],
        }),
      ),
      ...communityHandlers(),
    );
    renderAt(HOME);
    const user = userEvent.setup();
    const button = await screen.findByRole("button", { name: /Torres del Parque/ });
    await user.click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("link", { name: "Torres del Parque" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    await user.keyboard("{Escape}");
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(button).toHaveFocus();
    await user.click(button);
    await user.click(document.body);
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("link", { name: "Pinos" })).not.toBeInTheDocument();
  });

  it("shows only the summary cards the permissions allow, the example ones tagged", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers({ ...STANDING, permissions: ["gatehouse.operate"] }));
    renderAt(HOME);
    const gate = await screen.findByRole("region", { name: "En la portería" });
    expect(within(gate).getByText("Ejemplo")).toBeInTheDocument();
    // What waits on the whole administration is for whoever configures the community.
    expect(screen.queryByRole("region", { name: "Por resolver" })).not.toBeInTheDocument();
    // No units permission: no real total, and nothing about the account status.
    expect(screen.queryByRole("region", { name: "Total cargado" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Estado de cuenta" })).not.toBeInTheDocument();
    expect(screen.getByText(/muestran datos ficticios/)).toBeInTheDocument();
  });

  it("gives a resident the cards of their unit", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers({
        ...STANDING,
        relations: [{ unit_id: "u1", tower: "A", number: "101", kind: "owner" }],
      }),
    );
    renderAt(HOME);
    expect(await screen.findByRole("region", { name: "Para ti hoy" })).toBeInTheDocument();
    expect(screen.getByText(/Lo de tu unidad/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Por resolver" })).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Estado de cuenta" })).toBeInTheDocument();
    // An example button never acts.
    expect(screen.getByRole("button", { name: "Ver QR" })).toBeDisabled();
  });

  it("never shows a household member their unit's account status", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers({
        ...STANDING,
        relations: [{ unit_id: "u1", tower: "A", number: "101", kind: "household" }],
      }),
    );
    renderAt(HOME);
    expect(await screen.findByRole("region", { name: "Para ti hoy" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Estado de cuenta" })).not.toBeInTheDocument();
  });

  it("opens an owner's own account status, never the staff screen of every unit", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers({
        ...STANDING,
        relations: [{ unit_id: "u1", tower: "A", number: "101", kind: "owner" }],
      }),
    );
    renderAt(HOME);
    const menu = await screen.findByRole("navigation", { name: "Secciones del conjunto" });
    const link = within(menu).getByRole("link", { name: /^Estado de cuenta/ });
    expect(link).toHaveAttribute("href", `/c/${COMMUNITY_ID}/mi-estado-de-cuenta`);
    const user = userEvent.setup();
    await user.click(link);
    expect(await screen.findByRole("region", { name: "Tu unidad" })).toBeInTheDocument();
    expect(
      screen.queryByRole("table", { name: "Unidades con pendientes" }),
    ).not.toBeInTheDocument();
  });

  it("puts a side menu beside the screen, grouped, the unfinished entries marked as coming", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers({
        ...STANDING,
        permissions: ["units.manage", "gatehouse.operate"],
      }),
      http.get("*/api/communities/:id/units", () => HttpResponse.json([])),
    );
    renderAt(HOME);
    const menu = await screen.findByRole("navigation", { name: "Secciones del conjunto" });
    expect(within(menu).getByText("Conjunto")).toBeInTheDocument();
    expect(within(menu).getByText("Operación")).toBeInTheDocument();
    expect(within(menu).getByRole("link", { name: "Inicio" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(menu).getByRole("link", { name: "Unidades" })).toHaveAttribute(
      "href",
      `/c/${COMMUNITY_ID}/unidades`,
    );
    // Not connected yet: a link to its preview, read as coming.
    expect(within(menu).getByRole("link", { name: /^Portería.*Próximo/ })).toHaveAttribute(
      "href",
      `/c/${COMMUNITY_ID}/porteria`,
    );
  });

  it("opens a section that is not connected yet as a preview with example data", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers({ ...STANDING, permissions: ["gatehouse.operate"] }));
    renderAt(HOME);
    const menu = await screen.findByRole("navigation", { name: "Secciones del conjunto" });
    const user = userEvent.setup();
    await user.click(within(menu).getByRole("link", { name: /^Portería.*Próximo/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Portería" })).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("Vista previa con datos de ejemplo.");
    expect(screen.getByRole("note")).toHaveTextContent("aún no tiene fecha");
    expect(screen.getByRole("button", { name: "Registrar entrada" })).toBeDisabled();
    expect(within(menu).getByRole("link", { name: /^Portería.*Próximo/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("answers a preview the person does not see, or an unknown one, as not found", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers({ ...STANDING, permissions: ["gatehouse.operate"] }));
    renderAt(`${HOME}/avisos`);
    expect(await screen.findByText("No encontramos esta página.")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Avisos" })).not.toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole("link", { name: "Volver al inicio" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Torres del Parque" }),
    ).toBeInTheDocument();
  });

  it("marks the open screen in the menu and takes the person back to the start", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers({ ...STANDING, permissions: ["units.manage"] }),
      http.get("*/api/communities/:id/units", () => HttpResponse.json([])),
    );
    renderAt(`${HOME}/unidades`);
    const menu = await screen.findByRole("navigation", { name: "Secciones del conjunto" });
    expect(within(menu).getByRole("link", { name: "Unidades" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(menu).getByRole("link", { name: "Inicio" })).not.toHaveAttribute("aria-current");
    const user = userEvent.setup();
    await user.click(within(menu).getByRole("link", { name: "Inicio" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Torres del Parque" }),
    ).toBeInTheDocument();
  });

  it("sums the real coefficients on the summary and judges them against the tolerance", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers({
        person_id: null,
        is_platform_administrator: true,
        read_only: false,
        permissions: ["units.manage", "community.configure"],
        relations: [],
        temporary_pass_days: 1,
      }),
      http.get("*/api/communities/:id/units", () =>
        HttpResponse.json([unitBody("1", "101", "60.000000"), unitBody("1", "102", "39.990000")]),
      ),
      http.get("*/api/communities/:id/rules", () => HttpResponse.json(RULES)),
    );
    renderAt(HOME);
    // With no person here, the platform enters as itself, never as the community's administrator.
    expect(
      await screen.findByText("Entras como administración de la plataforma"),
    ).toBeInTheDocument();
    const total = screen.getByRole("region", { name: "Total cargado" });
    expect(await within(total).findByText("99,990000")).toBeInTheDocument();
    expect(within(total).queryByText("Ejemplo")).not.toBeInTheDocument();
    expect(within(total).getByText(/2 unidades/)).toHaveTextContent("Tolerancia: ±0,050 %");
    expect(within(total).getByText("Dentro de la tolerancia.")).toBeInTheDocument();
    expect(within(total).getByRole("link", { name: "Ver unidades" })).toHaveAttribute(
      "href",
      `/c/${COMMUNITY_ID}/unidades`,
    );
  });

  it("says when the total is outside the tolerance, and skips it without the rules", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers({ ...STANDING, permissions: ["units.manage", "community.configure"] }),
      http.get("*/api/communities/:id/units", () =>
        HttpResponse.json([unitBody("1", "101", "96.420000")]),
      ),
      http.get("*/api/communities/:id/rules", () => HttpResponse.json(RULES)),
    );
    renderAt(HOME);
    const total = await screen.findByRole("region", { name: "Total cargado" });
    expect(await within(total).findByText("Fuera de la tolerancia.")).toBeInTheDocument();
    // A person of this community who configures it is told so.
    expect(screen.getByText("Administras este conjunto")).toBeInTheDocument();
  });

  it("shows placeholders while the total loads, then the empty state", async () => {
    setAccessToken("token-1");
    let answer: (() => void) | undefined;
    server.use(
      ...communityHandlers({ ...STANDING, permissions: ["units.manage"] }),
      http.get("*/api/communities/:id/units", async () => {
        await new Promise<void>((resolve) => {
          answer = resolve;
        });
        return HttpResponse.json([]);
      }),
    );
    renderAt(HOME);
    expect(await screen.findByText("Cargando el total de coeficientes…")).toBeInTheDocument();
    answer?.();
    expect(await screen.findByText(/Aún no hay unidades cargadas/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Cargar unidades" })).toHaveAttribute(
      "href",
      `/c/${COMMUNITY_ID}/unidades`,
    );
    // Without the rules permission the tolerance is never judged.
    expect(screen.queryByText(/tolerancia/i)).not.toBeInTheDocument();
  });

  it("offers to retry the total when it fails, and hides it when it is not theirs", async () => {
    setAccessToken("token-1");
    let attempts = 0;
    server.use(
      ...communityHandlers({ ...STANDING, permissions: ["units.manage"] }),
      http.get("*/api/communities/:id/units", () => {
        attempts += 1;
        return attempts === 1
          ? HttpResponse.json({ detail: "boom" }, { status: 500 })
          : HttpResponse.json({ detail: "Forbidden" }, { status: 403 });
      }),
    );
    renderAt(HOME);
    expect(
      await screen.findByText("No pudimos cargar el total de coeficientes."),
    ).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Reintentar" }));
    await waitFor(() => {
      expect(screen.queryByRole("region", { name: "Total cargado" })).not.toBeInTheDocument();
    });
  });

  it("says when a coefficient cannot be read", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers({ ...STANDING, permissions: ["units.manage"] }),
      http.get("*/api/communities/:id/units", () =>
        HttpResponse.json([unitBody("1", "101", "no-es-un-número")]),
      ),
    );
    renderAt(HOME);
    expect(await screen.findByText(/No pudimos calcular el total/)).toBeInTheDocument();
  });

  it("says the screens open in stages when there is nothing to show yet", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers());
    renderAt(HOME);
    expect(await screen.findByText(/se van abriendo por etapas/)).toBeInTheDocument();
  });

  it("shows a loading message while the community arrives", async () => {
    setAccessToken("token-1");
    let answer: (() => void) | undefined;
    server.use(
      http.get("*/api/communities/:id", async () => {
        await new Promise<void>((resolve) => {
          answer = resolve;
        });
        return HttpResponse.json({ detail: "x" }, { status: 404 });
      }),
      ...communityHandlers(),
    );
    renderAt(HOME);
    expect(await screen.findByText("Cargando tu conjunto…")).toBeInTheDocument();
    answer?.();
    expect(await screen.findByText(/No encontramos este conjunto/)).toBeInTheDocument();
  });

  it("answers 404 as not found, with no hint of why, and a way back", async () => {
    setAccessToken("token-1");
    server.use(
      http.get("*/api/communities/:id", () =>
        HttpResponse.json({ detail: "Community not found" }, { status: 404 }),
      ),
      http.get("*/api/communities/:id/me", () =>
        HttpResponse.json({ detail: "Community not found" }, { status: 404 }),
      ),
    );
    renderAt(HOME);
    expect(await screen.findByText(/No encontramos este conjunto/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Volver a tus conjuntos" })).toHaveAttribute(
      "href",
      "/inicio",
    );
    expect(screen.queryByText("Community not found")).not.toBeInTheDocument();
  });

  it("treats a malformed community id in the URL as not found", async () => {
    setAccessToken("token-1");
    server.use(
      http.get("*/api/communities/:id", () => HttpResponse.json({ detail: [] }, { status: 422 })),
      http.get("*/api/communities/:id/me", () =>
        HttpResponse.json({ detail: [] }, { status: 422 }),
      ),
    );
    renderAt("/c/no-es-un-id");
    expect(await screen.findByText(/No encontramos este conjunto/)).toBeInTheDocument();
  });

  it("offers to retry when the community cannot be loaded", async () => {
    setAccessToken("token-1");
    let attempts = 0;
    server.use(
      http.get("*/api/communities/:id/me", () => {
        attempts += 1;
        return attempts === 1
          ? HttpResponse.json({ detail: "boom" }, { status: 500 })
          : HttpResponse.json(STANDING);
      }),
      ...communityHandlers(),
    );
    renderAt(HOME);
    expect(
      await screen.findByText("No pudimos cargar tu conjunto. Inténtalo de nuevo."),
    ).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "Reintentar" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Torres del Parque" }),
    ).toBeInTheDocument();
  });

  it("says the session ended when the renewal failed too", async () => {
    setAccessToken("token-1");
    server.use(
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "No session" }, { status: 401 }),
      ),
      http.get("*/api/communities/:id", () => HttpResponse.json({ detail: "x" }, { status: 401 })),
      http.get("*/api/communities/:id/me", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    renderAt(HOME);
    expect(
      await screen.findByText("Tu sesión terminó. Ingresa de nuevo para continuar."),
    ).toBeInTheDocument();
  });

  it("keeps the data of one community out of another's view", async () => {
    setAccessToken("token-1");
    server.use(
      http.get("*/api/communities/:id", ({ params }) =>
        HttpResponse.json({
          id: params["id"],
          name: params["id"] === COMMUNITY_ID ? "Torres del Parque" : "Pinos",
          nit: "900123456-8",
          city: "Bogotá",
          address: "x",
          created_at: "2026-01-01T00:00:00Z",
        }),
      ),
      ...communityHandlers(),
    );
    renderAt("/c/00000000-0000-4000-8000-0000000000c9");
    expect(await screen.findByRole("heading", { level: 1, name: "Pinos" })).toBeInTheDocument();
    expect(screen.queryByText("Torres del Parque")).not.toBeInTheDocument();
  });

  it("tells a platform administrator that a community with its own administration is read-only", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers({
        ...STANDING,
        person_id: null,
        is_platform_administrator: true,
        read_only: true,
        permissions: ["units.manage"],
      }),
      http.get("*/api/communities/:id/units", () => HttpResponse.json([])),
    );
    renderAt(HOME);
    expect(await screen.findByRole("note")).toHaveTextContent(
      "Solo lectura: este conjunto ya tiene administración.",
    );
  });

  it("says nothing of the kind to the community's own people", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers());
    renderAt(HOME);
    await screen.findByRole("heading", { level: 1, name: "Torres del Parque" });
    expect(screen.queryByText(/Solo lectura/)).not.toBeInTheDocument();
  });

  it("explains what each role sees, closed until asked", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers());
    renderAt(HOME);
    const summary = await screen.findByText("¿Qué ve cada papel?");
    const details = summary.closest("details");
    expect(details).not.toHaveAttribute("open");
    await userEvent.setup().click(summary);
    expect(details).toHaveAttribute("open");
    expect(screen.getByText(/Administración de la plataforma: todo/)).toBeVisible();
  });

  it("remembers the community on the device, and forgets it when it answers 404", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers());
    const first = renderAt(HOME);
    await screen.findByRole("heading", { level: 1, name: "Torres del Parque" });
    expect(lastCommunity()).toBe(COMMUNITY_ID);
    first.unmount();

    server.use(
      http.get("*/api/communities/:id/me", () =>
        HttpResponse.json({ detail: "Community not found" }, { status: 404 }),
      ),
    );
    renderAt(HOME);
    await screen.findByText(/No encontramos este conjunto/);
    expect(lastCommunity()).toBeNull();
  });

  it("draws the start's own shape while it loads", async () => {
    setAccessToken("token-1");
    const { promise: held, resolve: release } = Promise.withResolvers<undefined>();
    server.use(
      ...communityHandlers(),
      http.get("*/api/communities/:id/me", async () => {
        await held;
        return HttpResponse.json(STANDING);
      }),
    );
    const { container } = renderAt(HOME);
    expect(await screen.findByText("Cargando tu conjunto…")).toBeInTheDocument();
    expect(container.querySelector(".community-home .preview-grid")).not.toBeNull();
    expect(container.querySelectorAll(".preview-grid .preview-card")).toHaveLength(4);
    release(undefined);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Torres del Parque" }),
    ).toBeInTheDocument();
  });

  it("switching between two communities never shows one under the other", async () => {
    setAccessToken("token-1");
    server.use(
      http.get("*/api/communities/:id", ({ params }) =>
        HttpResponse.json(
          communityBody(String(params["id"]), params["id"] === COMMUNITY_ID ? "Torres" : "Pinos"),
        ),
      ),
      http.get("*/api/me/communities", () =>
        HttpResponse.json({
          communities: [
            { community_id: COMMUNITY_ID, name: "Torres", person_id: PERSON_ID },
            { community_id: OTHER_COMMUNITY_ID, name: "Pinos", person_id: PERSON_ID },
          ],
        }),
      ),
      ...communityHandlers(),
    );
    renderAt(HOME);
    const user = userEvent.setup();
    expect(await screen.findByRole("heading", { level: 1, name: "Torres" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Torres/ }));
    await user.click(await screen.findByRole("link", { name: "Pinos" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Pinos" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 1, name: "Torres" })).not.toBeInTheDocument();
  });
});
