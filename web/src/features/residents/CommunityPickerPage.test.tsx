import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import {
  COMMUNITY_ID,
  OTHER_COMMUNITY_ID,
  ME,
  PERSON_ID,
  communityHandlers,
} from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import { getAccessToken, setAccessToken } from "../../auth/session";
import { forgetCommunity, lastCommunity, rememberCommunity } from "./lastCommunity";

function refuse(): never {
  throw new Error("denied");
}

const mine = (...communities: { id: string; name: string }[]) =>
  http.get("*/api/me/communities", () =>
    HttpResponse.json({
      communities: communities.map((c) => ({
        community_id: c.id,
        name: c.name,
        person_id: PERSON_ID,
      })),
    }),
  );

describe("the last community entered on this device", () => {
  it("is offered first when it is one of the person's own", async () => {
    setAccessToken("token-1");
    rememberCommunity(OTHER_COMMUNITY_ID);
    server.use(
      ...communityHandlers(),
      mine({ id: COMMUNITY_ID, name: "Torres" }, { id: OTHER_COMMUNITY_ID, name: "Pinos" }),
    );
    renderAt("/inicio");
    const enter = await screen.findByRole("link", { name: "Entrar al último conjunto" });
    expect(enter).toHaveAttribute("href", `/c/${OTHER_COMMUNITY_ID}`);
    expect(enter).toHaveAccessibleDescription(
      "Pinos, el último en el que entraste en este dispositivo.",
    );
  });

  it("is never offered when it is not theirs (a shared device, or a community left)", async () => {
    setAccessToken("token-1");
    rememberCommunity("00000000-0000-4000-8000-0000000000ff");
    server.use(...communityHandlers(), mine({ id: COMMUNITY_ID, name: "Torres" }));
    renderAt("/inicio");
    expect(await screen.findByRole("link", { name: "Torres" })).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Entrar al último conjunto" }),
    ).not.toBeInTheDocument();
  });

  it("survives storage that refuses every access", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(refuse);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(refuse);
    expect(() => {
      rememberCommunity(COMMUNITY_ID);
      forgetCommunity(COMMUNITY_ID);
    }).not.toThrow();
    expect(lastCommunity()).toBeNull();
    vi.restoreAllMocks();
  });
});

describe("community picker", () => {
  it("restores the session after a reload and greets the person", async () => {
    let csrf: string | null = null;
    server.use(
      http.post("*/api/identity/refresh", ({ request }) => {
        csrf = request.headers.get("X-Requested-With");
        return HttpResponse.json({ access_token: "fresh", token_type: "bearer", expires_in: 900 });
      }),
      ...communityHandlers(),
      mine({ id: COMMUNITY_ID, name: "Torres" }, { id: OTHER_COMMUNITY_ID, name: "Pinos" }),
    );
    renderAt("/inicio");
    expect(await screen.findByRole("heading", { name: "Hola, Marta" })).toBeInTheDocument();
    expect(csrf).toBe("mi-conjunto");
  });

  it("sends a person with no session to sign in", async () => {
    server.use(
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "No session" }, { status: 401 }),
      ),
    );
    renderAt("/inicio");
    expect(
      await screen.findByRole("heading", { name: "Ingresar a Mi Conjunto" }),
    ).toBeInTheDocument();
  });

  it("lists the communities by name, each a link to its start", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers(),
      mine({ id: COMMUNITY_ID, name: "Torres" }, { id: OTHER_COMMUNITY_ID, name: "Pinos" }),
    );
    renderAt("/inicio");
    const link = await screen.findByRole("link", { name: "Torres" });
    expect(link).toHaveAttribute("href", `/c/${COMMUNITY_ID}`);
    expect(screen.getByRole("link", { name: "Pinos" })).toHaveAttribute(
      "href",
      `/c/${OTHER_COMMUNITY_ID}`,
    );
  });

  it("lists a lone community too, and never jumps in by itself", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers(), mine({ id: COMMUNITY_ID, name: "Torres" }));
    renderAt("/inicio");
    expect(await screen.findByRole("link", { name: "Torres" })).toHaveAttribute(
      "href",
      `/c/${COMMUNITY_ID}`,
    );
    expect(screen.getByRole("heading", { name: "Hola, Marta" })).toBeInTheDocument();
  });

  it("lets a former tenant leave the not-found screen instead of bouncing them back", async () => {
    setAccessToken("token-1");
    server.use(
      http.get("*/api/communities/:id", () => HttpResponse.json({ detail: "x" }, { status: 404 })),
      http.get("*/api/communities/:id/me", () =>
        HttpResponse.json({ detail: "x" }, { status: 404 }),
      ),
      http.get("*/api/identity/me", () => HttpResponse.json(ME)),
      mine({ id: COMMUNITY_ID, name: "Torres" }),
    );
    renderAt("/inicio");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("link", { name: "Torres" }));
    expect(await screen.findByText(/No encontramos este conjunto/)).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "Volver a tus conjuntos" }));
    expect(await screen.findByRole("heading", { name: "Hola, Marta" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Torres" })).toBeInTheDocument();
  });

  it("says so when the person belongs to no community", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers(), mine());
    renderAt("/inicio");
    expect(await screen.findByText(/Todavía no perteneces a ningún conjunto/)).toBeInTheDocument();
  });

  it("tells a platform administrator with no community how it is", async () => {
    setAccessToken("token-1");
    server.use(
      http.get("*/api/identity/me", () =>
        HttpResponse.json({ ...ME, is_platform_administrator: true }),
      ),
      mine(),
    );
    renderAt("/inicio");
    expect(
      await screen.findByText(/Aún no hay conjuntos a los que puedas entrar/),
    ).toBeInTheDocument();
    expect(screen.getByText("Administras la plataforma")).toBeInTheDocument();
    const panel = screen.getByRole("link", { name: "Ir al panel de la plataforma" });
    expect(panel).toHaveAttribute("href", "/plataforma");
    // The button says where it leads, so it is not mistaken for a community.
    expect(panel).toHaveAccessibleDescription(
      "Todos los conjuntos de Mi Conjunto y el alta de conjuntos nuevos.",
    );
  });

  it("offers no platform panel to anyone else", async () => {
    setAccessToken("token-1");
    server.use(
      http.get("*/api/identity/me", () => HttpResponse.json(ME)),
      mine(),
    );
    renderAt("/inicio");
    expect(await screen.findByText(/Todavía no perteneces a ningún conjunto/)).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Ir al panel de la plataforma" }),
    ).not.toBeInTheDocument();
  });

  it("shows a loading message while the list arrives", async () => {
    setAccessToken("token-1");
    let answer: (() => void) | undefined;
    server.use(
      http.get("*/api/identity/me", () => HttpResponse.json(ME)),
      http.get("*/api/me/communities", async () => {
        await new Promise<void>((resolve) => {
          answer = resolve;
        });
        return HttpResponse.json({ communities: [] });
      }),
    );
    renderAt("/inicio");
    expect(await screen.findByText("Cargando tus conjuntos…")).toBeInTheDocument();
    answer?.();
    expect(await screen.findByText(/Todavía no perteneces/)).toBeInTheDocument();
  });

  it("offers to retry when the list cannot be loaded", async () => {
    setAccessToken("token-1");
    let attempts = 0;
    server.use(
      http.get("*/api/identity/me", () => HttpResponse.json(ME)),
      http.get("*/api/me/communities", () => {
        attempts += 1;
        return attempts === 1
          ? HttpResponse.json({ detail: "boom" }, { status: 500 })
          : HttpResponse.json({ communities: [] });
      }),
    );
    renderAt("/inicio");
    expect(
      await screen.findByText("No pudimos cargar tus conjuntos. Inténtalo de nuevo."),
    ).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText(/Todavía no perteneces/)).toBeInTheDocument();
  });

  it("says the session ended only when the renewal failed too", async () => {
    setAccessToken("token-1");
    server.use(
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "No session" }, { status: 401 }),
      ),
      http.get("*/api/identity/me", () => HttpResponse.json({ detail: "x" }, { status: 401 })),
      http.get("*/api/me/communities", () => HttpResponse.json({ detail: "x" }, { status: 401 })),
    );
    renderAt("/inicio");
    expect(
      await screen.findByText("Tu sesión terminó. Ingresa de nuevo para continuar."),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ingresar" })).toHaveAttribute("href", "/ingresar");
  });

  it("renews an expired token on its own and shows the communities", async () => {
    setAccessToken("expired");
    server.use(
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ access_token: "fresh", token_type: "bearer", expires_in: 900 }),
      ),
      http.get("*/api/identity/me", ({ request }) =>
        request.headers.get("Authorization") === "Bearer fresh"
          ? HttpResponse.json(ME)
          : HttpResponse.json({ detail: "Expired" }, { status: 401 }),
      ),
      http.get("*/api/me/communities", ({ request }) =>
        request.headers.get("Authorization") === "Bearer fresh"
          ? HttpResponse.json({ communities: [] })
          : HttpResponse.json({ detail: "Expired" }, { status: 401 }),
      ),
    );
    renderAt("/inicio");
    expect(await screen.findByText(/Todavía no perteneces/)).toBeInTheDocument();
    expect(getAccessToken()).toBe("fresh");
  });

  it("signs out: ends the session and goes to the public page", async () => {
    setAccessToken("token-1");
    let csrf: string | null = null;
    server.use(
      ...communityHandlers(),
      mine(),
      http.post("*/api/identity/logout", ({ request }) => {
        csrf = request.headers.get("X-Requested-With");
        return new HttpResponse(null, { status: 204 });
      }),
    );
    renderAt("/inicio");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Cerrar sesión" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: /Tu conjunto, fuera del cuaderno/ }),
    ).toBeInTheDocument();
    expect(getAccessToken()).toBeNull();
    expect(csrf).toBe("mi-conjunto");
  });

  it("says when signing out failed and keeps the session", async () => {
    setAccessToken("token-1");
    server.use(
      ...communityHandlers(),
      mine(),
      http.post("*/api/identity/logout", () => HttpResponse.json({ detail: "x" }, { status: 500 })),
    );
    renderAt("/inicio");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Cerrar sesión" }));
    expect(
      await screen.findByText("No pudimos cerrar la sesión. Inténtalo de nuevo."),
    ).toBeInTheDocument();
    expect(getAccessToken()).toBe("token-1");
  });
});
