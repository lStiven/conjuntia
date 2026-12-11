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
import { setAccessToken } from "../../auth/session";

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
    expect(screen.getByRole("link", { name: "Cambiar de conjunto" })).toHaveAttribute(
      "href",
      "/inicio",
    );
    expect(screen.getByRole("button", { name: "Cerrar sesión" })).toBeInTheDocument();
  });

  it("shows only what the permissions allow, the unfinished ones marked as coming", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers({ ...STANDING, permissions: ["gatehouse.operate"] }));
    renderAt(HOME);
    expect(await screen.findByRole("heading", { level: 2, name: "Portería" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Reglas" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Unidades" })).not.toBeInTheDocument();
    expect(screen.getByText("Próximo")).toBeInTheDocument();
  });

  it("puts a side menu beside the screen, grouped, the unfinished entries marked as coming", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers({
        ...STANDING,
        permissions: ["units.manage", "gatehouse.operate"],
      }),
    );
    renderAt(HOME);
    const menu = await screen.findByRole("navigation", { name: "Secciones del conjunto" });
    expect(within(menu).getByRole("heading", { name: "Conjunto" })).toBeInTheDocument();
    expect(within(menu).getByRole("heading", { name: "Operación" })).toBeInTheDocument();
    expect(within(menu).getByRole("link", { name: "Inicio" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(menu).getByRole("link", { name: "Unidades" })).toHaveAttribute(
      "href",
      `/c/${COMMUNITY_ID}/unidades`,
    );
    // Unfinished: no link, read as coming.
    expect(within(menu).queryByRole("link", { name: /Portería/ })).not.toBeInTheDocument();
    expect(within(menu).getByText(/Portería/)).toHaveAttribute("aria-disabled", "true");
    expect(within(menu).getAllByText("(Próximo)", { exact: false }).length).toBeGreaterThan(0);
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

  it("links a finished section's card to its screen and leaves the unfinished ones plain", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers({ ...STANDING, permissions: ["units.manage"] }));
    renderAt(HOME);
    const card = (await screen.findByRole("heading", { level: 2, name: "Unidades" })).closest("li");
    if (card === null) {
      throw new Error("The units card is missing");
    }
    expect(within(card).getByRole("link", { name: "Unidades" })).toHaveAttribute(
      "href",
      `/c/${COMMUNITY_ID}/unidades`,
    );
    expect(screen.getByRole("heading", { level: 2, name: "Estado de cuenta" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Estado de cuenta" })).not.toBeInTheDocument();
  });

  it("marks a platform administrator", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers({
        person_id: null,
        is_platform_administrator: true,
        permissions: ["units.manage", "community.configure"],
        relations: [],
      }),
    );
    renderAt(HOME);
    expect(await screen.findByText("Administras la plataforma")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Unidades" })).toBeInTheDocument();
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
    await user.click(screen.getByRole("link", { name: "Cambiar de conjunto" }));
    await user.click(await screen.findByRole("link", { name: "Pinos" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Pinos" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 1, name: "Torres" })).not.toBeInTheDocument();
  });
});
