import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { ME } from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import { setAccessToken } from "../../auth/session";

const PANEL = { ...ME, is_platform_administrator: true };

function signedIn(account: typeof ME = PANEL) {
  setAccessToken("token-1");
  server.use(http.get("*/api/identity/me", () => HttpResponse.json(account)));
}

describe("platform panel", () => {
  it("keeps the panel behind a session", async () => {
    server.use(
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "No session" }, { status: 401 }),
      ),
    );
    renderAt("/plataforma");
    expect(
      await screen.findByRole("heading", { name: "Ingresar a Mi Conjunto" }),
    ).toBeInTheDocument();
  });

  it("is open to a platform administrator who belongs to no community", async () => {
    signedIn();
    renderAt("/plataforma");
    expect(
      await screen.findByRole("heading", { level: 1, name: "Plataforma" }),
    ).toBeInTheDocument();
    const menu = screen.getByRole("navigation", { name: "Secciones de la plataforma" });
    expect(within(menu).getByRole("link", { name: "Inicio" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(menu).getByText("Administración")).toBeInTheDocument();
    // Nothing is finished yet: the entries are marked as coming, never links.
    expect(within(menu).queryByRole("link", { name: /Crear conjunto/ })).not.toBeInTheDocument();
    expect(within(menu).getAllByText("(Próximo)", { exact: false })).toHaveLength(2);
    expect(screen.getByText(/aún no existen en el sistema/)).toBeInTheDocument();
    expect(screen.getAllByText("Próximo").length).toBeGreaterThan(0);
  });

  it("says nothing exists to anyone who is not a platform administrator", async () => {
    signedIn(ME);
    renderAt("/plataforma");
    expect(await screen.findByRole("alert")).toHaveTextContent("No encontramos esta página");
    expect(
      screen.queryByRole("navigation", { name: "Secciones de la plataforma" }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Volver a tus conjuntos" })).toHaveAttribute(
      "href",
      "/inicio",
    );
  });

  it("says loading while the account is on its way", async () => {
    setAccessToken("token-1");
    server.use(
      http.get("*/api/identity/me", async () => {
        await new Promise((resolve) => setTimeout(resolve, 50));
        return HttpResponse.json(PANEL);
      }),
    );
    renderAt("/plataforma");
    expect(await screen.findByText("Cargando el panel…")).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { level: 1, name: "Plataforma" }),
    ).toBeInTheDocument();
  });

  it("offers to retry when the account fails to load", async () => {
    setAccessToken("token-1");
    let calls = 0;
    server.use(
      http.get("*/api/identity/me", () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ detail: "boom" }, { status: 500 })
          : HttpResponse.json(PANEL);
      }),
    );
    renderAt("/plataforma");
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos cargar el panel");
    await userEvent.setup().click(screen.getByRole("button", { name: "Reintentar" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Plataforma" }),
    ).toBeInTheDocument();
  });

  it("says the session ended on a 401 the renewal could not fix", async () => {
    setAccessToken("token-1");
    server.use(
      http.get("*/api/identity/me", () => HttpResponse.json({ detail: "x" }, { status: 401 })),
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    renderAt("/plataforma");
    expect(await screen.findByRole("alert")).toHaveTextContent("Tu sesión terminó");
    expect(screen.getByRole("link", { name: "Ingresar" })).toHaveAttribute("href", "/ingresar");
  });
});
