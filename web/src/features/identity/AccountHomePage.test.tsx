import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import { getAccessToken, setAccessToken } from "../../auth/session";

const ME = {
  id: "00000000-0000-4000-8000-000000000001",
  email: "marta.rojas@correo.com",
  full_name: "Marta Rojas Díaz",
  is_platform_administrator: false,
};
const TOKEN = { access_token: "fresh", token_type: "bearer", expires_in: 900 };

describe("account start", () => {
  it("restores the session from the refresh cookie after a reload", async () => {
    let csrf: string | null = null;
    server.use(
      http.post("*/api/identity/refresh", ({ request }) => {
        csrf = request.headers.get("X-Requested-With");
        return HttpResponse.json(TOKEN);
      }),
      http.get("*/api/identity/me", ({ request }) => {
        expect(request.headers.get("Authorization")).toBe("Bearer fresh");
        return HttpResponse.json(ME);
      }),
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

  it("shows who the session belongs to and says what comes next", async () => {
    setAccessToken("token-1");
    server.use(http.get("*/api/identity/me", () => HttpResponse.json(ME)));
    renderAt("/inicio");
    expect(await screen.findByRole("heading", { name: "Hola, Marta" })).toBeInTheDocument();
    expect(screen.getByText("marta.rojas@correo.com")).toBeInTheDocument();
    expect(screen.getByText(/llegan con el hito 8/)).toBeInTheDocument();
    expect(screen.queryByText("Administras la plataforma")).not.toBeInTheDocument();
  });

  it("marks a platform administrator", async () => {
    setAccessToken("token-1");
    server.use(
      http.get("*/api/identity/me", () =>
        HttpResponse.json({ ...ME, is_platform_administrator: true }),
      ),
    );
    renderAt("/inicio");
    expect(await screen.findByText("Administras la plataforma")).toBeInTheDocument();
  });

  it("shows a loading message while the account arrives", async () => {
    setAccessToken("token-1");
    let answer: (() => void) | undefined;
    server.use(
      http.get("*/api/identity/me", async () => {
        await new Promise<void>((resolve) => {
          answer = resolve;
        });
        return HttpResponse.json(ME);
      }),
    );
    renderAt("/inicio");
    expect(await screen.findByText("Cargando tu cuenta…")).toBeInTheDocument();
    answer?.();
    expect(await screen.findByRole("heading", { name: "Hola, Marta" })).toBeInTheDocument();
  });

  it("renews an expired access token from the refresh cookie instead of saying the session ended", async () => {
    setAccessToken("expired");
    let refreshes = 0;
    server.use(
      http.get("*/api/identity/me", ({ request }) =>
        request.headers.get("Authorization") === "Bearer fresh"
          ? HttpResponse.json(ME)
          : HttpResponse.json({ detail: "Not authenticated" }, { status: 401 }),
      ),
      http.post("*/api/identity/refresh", () => {
        refreshes += 1;
        return HttpResponse.json(TOKEN);
      }),
    );
    renderAt("/inicio");
    expect(await screen.findByRole("heading", { name: "Hola, Marta" })).toBeInTheDocument();
    expect(refreshes).toBe(1);
    expect(getAccessToken()).toBe("fresh");
    expect(screen.queryByText(/Tu sesión terminó/)).not.toBeInTheDocument();
  });

  it("says the session ended only when the refresh cookie is no good either", async () => {
    setAccessToken("expired");
    server.use(
      http.get("*/api/identity/me", () =>
        HttpResponse.json({ detail: "Not authenticated" }, { status: 401 }),
      ),
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "No session" }, { status: 401 }),
      ),
    );
    renderAt("/inicio");
    expect(
      await screen.findByText("Tu sesión terminó. Ingresa de nuevo para continuar."),
    ).toBeInTheDocument();
    expect(getAccessToken()).toBeNull();
    expect(screen.getByRole("link", { name: "Ingresar" })).toHaveAttribute("href", "/ingresar");
  });

  it("keeps the new session when someone signs in again after a session ended on this screen", async () => {
    setAccessToken("expired");
    server.use(
      http.get("*/api/identity/me", ({ request }) =>
        request.headers.get("Authorization") === "Bearer token-2"
          ? HttpResponse.json(ME)
          : HttpResponse.json({ detail: "Not authenticated" }, { status: 401 }),
      ),
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "No session" }, { status: 401 }),
      ),
      http.post("*/api/identity/token", () =>
        HttpResponse.json({ access_token: "token-2", token_type: "bearer", expires_in: 900 }),
      ),
    );
    renderAt("/inicio");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("link", { name: "Ingresar" }));
    await user.type(await screen.findByLabelText("Correo electrónico"), "marta.rojas@correo.com");
    await user.type(screen.getByLabelText("Contraseña"), "clave-larga-correcta");
    await user.click(screen.getByRole("button", { name: "Ingresar" }));
    expect(await screen.findByRole("heading", { name: "Hola, Marta" })).toBeInTheDocument();
    expect(getAccessToken()).toBe("token-2");
  });

  it("lets the person retry when the account cannot be loaded", async () => {
    setAccessToken("token-1");
    let attempts = 0;
    server.use(
      http.get("*/api/identity/me", () => {
        attempts += 1;
        return attempts === 1
          ? HttpResponse.json({ detail: "boom" }, { status: 500 })
          : HttpResponse.json(ME);
      }),
    );
    renderAt("/inicio");
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos cargar tu cuenta");
    await userEvent.setup().click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("heading", { name: "Hola, Marta" })).toBeInTheDocument();
  });

  it("signs out: ends the session on the server, forgets the token and goes to the front page", async () => {
    setAccessToken("token-1");
    let csrf: string | null = null;
    server.use(
      http.get("*/api/identity/me", () => HttpResponse.json(ME)),
      http.post("*/api/identity/logout", ({ request }) => {
        csrf = request.headers.get("X-Requested-With");
        return new HttpResponse(null, { status: 204 });
      }),
    );
    renderAt("/inicio");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Cerrar sesión" }));
    expect(
      await screen.findByRole("heading", { name: /Tu conjunto, fuera del cuaderno/ }),
    ).toBeInTheDocument();
    expect(getAccessToken()).toBeNull();
    expect(csrf).toBe("mi-conjunto");
  });

  it("lets the person end the session even when the account could not be loaded", async () => {
    setAccessToken("token-1");
    server.use(
      http.get("*/api/identity/me", () => HttpResponse.json({ detail: "boom" }, { status: 500 })),
      http.post("*/api/identity/logout", () => new HttpResponse(null, { status: 204 })),
    );
    renderAt("/inicio");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Cerrar sesión" }));
    expect(
      await screen.findByRole("heading", { name: /Tu conjunto, fuera del cuaderno/ }),
    ).toBeInTheDocument();
    expect(getAccessToken()).toBeNull();
  });

  it("keeps the session and says so when it could not be ended", async () => {
    setAccessToken("token-1");
    server.use(
      http.get("*/api/identity/me", () => HttpResponse.json(ME)),
      http.post("*/api/identity/logout", () => HttpResponse.error()),
    );
    renderAt("/inicio");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Cerrar sesión" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos cerrar la sesión");
    expect(getAccessToken()).toBe("token-1");
    expect(screen.getByRole("button", { name: "Cerrar sesión" })).toBeEnabled();
  });
});
