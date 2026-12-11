import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { ME } from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import { setAccessToken } from "../../auth/session";

function community(id: string, name: string, city: string) {
  return {
    id,
    name,
    nit: "900123456-7",
    city,
    address: "Calle 1 # 2-3",
    created_at: "2026-12-02T03:00:00Z",
  };
}

function signedIn() {
  setAccessToken("token-1");
  server.use(
    http.get("*/api/identity/me", () =>
      HttpResponse.json({ ...ME, is_platform_administrator: true }),
    ),
  );
}

describe("communities list", () => {
  it("lists every community with its NIT, city and creation day in Colombia's time", async () => {
    signedIn();
    server.use(
      http.get("*/api/communities", () =>
        HttpResponse.json({
          communities: [
            community("00000000-0000-4000-8000-0000000000c1", "Altos de Ejemplo", "Bogotá"),
            community("00000000-0000-4000-8000-0000000000c2", "Reserva del Río", "Medellín"),
          ],
        }),
      ),
    );
    renderAt("/plataforma/conjuntos");
    const table = await screen.findByRole("table", { name: "Conjuntos de la plataforma" });
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    const first = within(table).getByRole("row", { name: /Altos de Ejemplo/ });
    expect(within(first).getByRole("rowheader", { name: "Altos de Ejemplo" })).toBeVisible();
    expect(within(first).getByText("Bogotá")).toBeVisible();
    // 03:00 UTC is still the previous evening in Bogotá.
    expect(within(first).getByText("1/12/2026")).toBeVisible();
    expect(screen.getByText("2 conjuntos")).toBeInTheDocument();
  });

  it("opens from the menu and says when nothing is registered, offering to create one", async () => {
    signedIn();
    server.use(http.get("*/api/communities", () => HttpResponse.json({ communities: [] })));
    renderAt("/plataforma");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("link", { name: "Conjuntos" }));
    expect(await screen.findByText("Aún no hay conjuntos registrados.")).toBeInTheDocument();
    expect(
      within(screen.getByRole("main")).getByRole("link", { name: "Crear conjunto" }),
    ).toHaveAttribute("href", "/plataforma/crear");
  });

  it("says it is loading while the list is on its way", async () => {
    signedIn();
    server.use(
      http.get("*/api/communities", async () => {
        await new Promise((resolve) => setTimeout(resolve, 50));
        return HttpResponse.json({ communities: [] });
      }),
    );
    renderAt("/plataforma/conjuntos");
    expect(await screen.findByText("Cargando los conjuntos…")).toBeInTheDocument();
    expect(await screen.findByText("Aún no hay conjuntos registrados.")).toBeInTheDocument();
  });

  it("offers to retry after a server failure", async () => {
    signedIn();
    let calls = 0;
    server.use(
      http.get("*/api/communities", () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ detail: "boom" }, { status: 500 })
          : HttpResponse.json({ communities: [] });
      }),
    );
    renderAt("/plataforma/conjuntos");
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos cargar los conjuntos");
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("Aún no hay conjuntos registrados.")).toBeInTheDocument();
  });

  it("answers a refused list with its reason and no retry", async () => {
    signedIn();
    server.use(
      http.get("*/api/communities", () =>
        HttpResponse.json({ detail: "Platform administrators only" }, { status: 403 }),
      ),
    );
    renderAt("/plataforma/conjuntos");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Solo la administración de la plataforma puede ver los conjuntos.",
    );
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("sends a person whose session ended to sign in", async () => {
    signedIn();
    server.use(
      http.get("*/api/communities", () => HttpResponse.json({ detail: "x" }, { status: 401 })),
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    renderAt("/plataforma/conjuntos");
    expect(await screen.findByRole("alert")).toHaveTextContent("Tu sesión terminó");
    expect(screen.getByRole("link", { name: "Ingresar" })).toHaveAttribute("href", "/ingresar");
  });
});
