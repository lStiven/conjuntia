import { screen } from "@testing-library/react";
import { delay, http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { renderAt } from "../../tests/render";
import { server } from "../../tests/server";

describe("routes", () => {
  it("shows the public page at /", async () => {
    renderAt("/");
    expect(
      await screen.findByRole("heading", { level: 1, name: /Tu conjunto, fuera del cuaderno/ }),
    ).toBeInTheDocument();
  });

  it("shows the sign-in page at /ingresar", async () => {
    renderAt("/ingresar");
    expect(
      await screen.findByRole("heading", { name: "Ingresar a Mi Conjunto" }),
    ).toBeInTheDocument();
  });

  it("keeps /inicio behind a session", async () => {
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

  it("says the app is opening while the session comes back, never an empty page", async () => {
    server.use(
      http.post("*/api/identity/refresh", async () => {
        await delay(600);
        return HttpResponse.json({ detail: "No session" }, { status: 401 });
      }),
    );
    renderAt("/inicio");
    expect(await screen.findByText("Abriendo Mi Conjunto…")).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "Ingresar a Mi Conjunto" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Abriendo Mi Conjunto…")).not.toBeInTheDocument();
  });

  it("shows not found for an unknown path, with a way to sign in", async () => {
    renderAt("/no-existe");
    expect(await screen.findByRole("heading", { name: "No encontrado" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ingresar" })).toHaveAttribute("href", "/ingresar");
  });
});
