import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import {
  COMMUNITY_ID,
  OTHER_COMMUNITY_ID,
  PERSON_ID,
  STANDING,
  communityBody,
  communityHandlers,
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
    // What waits on the administration, and the account status, are not theirs to see.
    expect(screen.queryByText(/por resolver/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Estado de cuenta" })).not.toBeInTheDocument();
    expect(screen.getByText(/muestran datos ficticios/)).toBeInTheDocument();
  });

  it("gives a resident the example of their start and the way to their real screens", async () => {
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
    expect(screen.queryByText(/por resolver/i)).not.toBeInTheDocument();
    // Their real screens are in the menu; no example repeats what is already connected.
    expect(screen.queryByRole("region", { name: "Estado de cuenta" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Visitantes" })).toBeInTheDocument();
    // An example button never acts.
    for (const button of screen.getAllByRole("button", { name: "Ver paquete" })) {
      expect(button).toBeDisabled();
    }
  });

  it("puts a side menu beside the screen, grouped, the unfinished entries marked as coming", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers({
        ...STANDING,
        permissions: ["units.manage", "gatehouse.operate", "reservations.approve"],
      }),
      http.get("*/api/communities/:id/units", () => HttpResponse.json([])),
    );
    renderAt(HOME);
    const menu = await screen.findByRole("navigation", { name: "Secciones del conjunto" });
    expect(within(menu).getByText("Conjunto")).toBeInTheDocument();
    expect(within(menu).getByRole("link", { name: "Inicio" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(menu).getByRole("link", { name: "Unidades" })).toHaveAttribute(
      "href",
      `/c/${COMMUNITY_ID}/unidades`,
    );
    expect(within(menu).getByRole("link", { name: "Portería" })).toHaveAttribute(
      "href",
      `/c/${COMMUNITY_ID}/porteria`,
    );
    // Not connected yet: in the closed group, a link to its preview, read as coming.
    expect(within(menu).queryByRole("link", { name: /^Reservas/ })).not.toBeInTheDocument();
    await userEvent.setup().click(within(menu).getByRole("button", { name: "Próximamente 1" }));
    expect(within(menu).getByRole("link", { name: /^Reservas.*Próximo/ })).toHaveAttribute(
      "href",
      `/c/${COMMUNITY_ID}/reservas`,
    );
  });

  it("opens a section that is not connected yet as a preview with example data", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers({ ...STANDING, permissions: ["reservations.approve"] }));
    renderAt(HOME);
    const menu = await screen.findByRole("navigation", { name: "Secciones del conjunto" });
    expect(screen.getByText(/^Las secciones atenuadas aún no están conectadas/)).toBeVisible();
    const user = userEvent.setup();
    await user.click(within(menu).getByRole("link", { name: /^Reservas.*Próximo/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Reservas" })).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("Vista previa con datos de ejemplo.");
    expect(screen.getByRole("note")).toHaveTextContent("Llega con el hito M13");
    expect(within(menu).getByRole("link", { name: /^Reservas.*Próximo/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("explains no dimmed sections to whoever has every one of theirs connected", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers({ ...STANDING, permissions: ["gatehouse.operate"] }));
    renderAt(HOME);
    const menu = await screen.findByRole("navigation", { name: "Secciones del conjunto" });
    expect(within(menu).getByRole("link", { name: "Portería" })).toBeInTheDocument();
    expect(screen.queryByText(/secciones atenuadas/)).not.toBeInTheDocument();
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
      await screen.findByRole("heading", { level: 1, name: "Deja listo tu conjunto" }),
    ).toBeInTheDocument();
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

  it.each([
    ["one card, before the first visit", null, 0, 1],
    ["the matters of the last visit", "matters:2", 2, 0],
    ["the cards of the last visit", "cards:2", 0, 2],
  ])("draws while it loads %s", async (_what, kept, matters, cards) => {
    const start = `mi-conjunto.start:${COMMUNITY_ID}`;
    if (kept === null) {
      localStorage.removeItem(start);
    } else {
      localStorage.setItem(start, kept);
    }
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
    // The loaded cards' own classes, so nothing jumps when they arrive.
    expect(container.querySelectorAll(".community-home .matters .matter")).toHaveLength(matters);
    expect(container.querySelectorAll(".community-home .preview-card")).toHaveLength(cards);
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
