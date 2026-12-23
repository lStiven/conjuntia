import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { http, HttpResponse } from "msw";
import { COMMUNITY_ID, ME, STANDING, communityHandlers, unitBody } from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import type { MyStanding } from "../../api/generated/model";
import { setAccessToken } from "../../auth/session";

const HOME = `/c/${COMMUNITY_ID}`;
const ADMIN: MyStanding = {
  ...STANDING,
  permissions: ["community.configure", "units.manage"],
};
const OWNER: MyStanding = {
  ...STANDING,
  relations: [{ unit_id: "u1", tower: "2", number: "504", kind: "owner" }],
};

/** A phone: only the panel's narrow query matches (design roadmap 2.1). */
beforeEach(() => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query === "(max-width: 1039px)",
    media: query,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function bar() {
  return screen.findByRole("navigation", { name: "Secciones del conjunto" });
}

describe("the panel's menu on a phone", () => {
  it("puts the start and the administration's daily screens at the bottom, the rest in Más", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers(ADMIN));
    renderAt(HOME);
    const nav = await bar();
    const entries = within(nav)
      .getAllByRole("listitem")
      .map((item) => item.textContent);
    expect(entries).toEqual(["Inicio", "Unidades", "Residentes", "Estado de cuenta", "Más"]);
    // The header is one line: the appearance controls and signing out wait in Más.
    expect(screen.queryByRole("button", { name: "Cerrar sesión" })).not.toBeInTheDocument();

    const user = userEvent.setup();
    const more = within(nav).getByRole("button", { name: "Más" });
    expect(more).toHaveAttribute("aria-expanded", "false");
    await user.click(more);
    const sheet = screen.getByRole("dialog", { name: "Más" });
    expect(within(sheet).getByRole("link", { name: "Roles" })).toBeInTheDocument();
    expect(within(sheet).getByRole("link", { name: "Reglas" })).toBeInTheDocument();
    expect(within(sheet).queryByRole("link", { name: "Unidades" })).not.toBeInTheDocument();
    // What is not connected yet waits in its own closed group.
    expect(within(sheet).queryByRole("link", { name: /Avisos/ })).not.toBeInTheDocument();
    await user.click(within(sheet).getByRole("button", { name: /^Próximamente/ }));
    expect(within(sheet).getByRole("link", { name: /Avisos/ })).toBeVisible();
    expect(within(sheet).getByText(/Abren una vista previa/)).toBeVisible();
    expect(
      within(sheet).getByRole("button", { name: "Cambiar entre día y noche" }),
    ).toBeInTheDocument();
    expect(within(sheet).getByRole("button", { name: "Cerrar sesión" })).toBeInTheDocument();

    // Escape closes it and gives the focus back to Más.
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Más" })).not.toBeInTheDocument();
    expect(more).toHaveFocus();
  });

  it("closes the sheet on the screen chosen in it and marks Más while that screen is open", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers(ADMIN));
    renderAt(HOME);
    const user = userEvent.setup();
    await user.click(within(await bar()).getByRole("button", { name: "Más" }));
    await user.click(
      within(screen.getByRole("dialog", { name: "Más" })).getByRole("link", { name: "Reglas" }),
    );
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Más" })).not.toBeInTheDocument();
    });
    expect(
      within(await bar()).getByRole("button", { name: /^Más.*la pantalla abierta está aquí/ }),
    ).toBeInTheDocument();
  });

  it("gives a resident their unit, inbox and account status, previews included", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers(OWNER));
    renderAt(HOME);
    const nav = await bar();
    const entries = within(nav)
      .getAllByRole("listitem")
      .map((item) => item.textContent);
    expect(entries).toEqual([
      "Inicio",
      "Mi unidad (Próximo)",
      "Bandeja (Próximo)",
      "Estado de cuenta (Próximo)",
      "Más",
    ]);
    const user = userEvent.setup();
    await user.click(within(nav).getByRole("button", { name: "Más" }));
    // Whatever is left (an owner's assemblies and lottery) is in the sheet, by group.
    const sheet = screen.getByRole("dialog", { name: "Más" });
    expect(within(sheet).getByText("Decisiones")).toBeInTheDocument();
    expect(within(sheet).getByRole("link", { name: /Asambleas/ })).toBeInTheDocument();
  });

  it("shows only what a role has, and Más with the controls even when nothing else is left", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers({ ...STANDING, permissions: ["gatehouse.operate"] }));
    renderAt(HOME);
    const nav = await bar();
    const entries = within(nav)
      .getAllByRole("listitem")
      .map((item) => item.textContent);
    expect(entries).toEqual(["Inicio", "Portería (Próximo)", "Más"]);
    const user = userEvent.setup();
    await user.click(within(nav).getByRole("button", { name: "Más" }));
    const sheet = screen.getByRole("dialog", { name: "Más" });
    expect(within(sheet).queryByRole("navigation")).not.toBeInTheDocument();
    expect(within(sheet).getByRole("button", { name: "Cerrar sesión" })).toBeInTheDocument();
  });

  it("keeps the bar's place while the menu loads", async () => {
    setAccessToken("token-1");
    server.use(...communityHandlers(ADMIN));
    const { container } = renderAt(HOME);
    await waitFor(() => {
      expect(container.querySelector(".skeleton-bottom")).not.toBeNull();
    });
    await bar();
    expect(container.querySelector(".skeleton-bottom")).toBeNull();
  });

  it("puts the platform's three entries in the bar", async () => {
    setAccessToken("token-1");
    server.use(
      http.get("*/api/identity/me", () =>
        HttpResponse.json({ ...ME, is_platform_administrator: true }),
      ),
    );
    renderAt("/plataforma/crear");
    const nav = await screen.findByRole("navigation", { name: "Secciones de la plataforma" });
    const entries = within(nav)
      .getAllByRole("listitem")
      .map((item) => item.textContent);
    expect(entries).toEqual(["Inicio", "Conjuntos", "Crear conjunto", "Más"]);
    expect(within(nav).getByRole("link", { name: "Crear conjunto" })).toHaveClass("on");
  });

  it("keeps signing out in the header when the community cannot be loaded", async () => {
    setAccessToken("token-1");
    server.use(
      http.get("*/api/communities/:id/me", () =>
        HttpResponse.json({ detail: "boom" }, { status: 500 }),
      ),
      ...communityHandlers(),
    );
    renderAt(HOME);
    expect(
      await screen.findByText("No pudimos cargar tu conjunto. Inténtalo de nuevo."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cerrar sesión" })).toBeVisible();
  });

  it("keeps what the person typed when the screen crosses from computer to phone width", async () => {
    let phone = false;
    const changed = new Set<() => void>();
    vi.stubGlobal("matchMedia", (query: string) => ({
      get matches() {
        return phone && query === "(max-width: 1039px)";
      },
      media: query,
      addEventListener: (_: string, listener: () => void) => changed.add(listener),
      removeEventListener: (_: string, listener: () => void) => changed.delete(listener),
    }));
    setAccessToken("token-1");
    server.use(
      ...communityHandlers(ADMIN),
      http.get("*/api/communities/:id/units", () =>
        HttpResponse.json([unitBody("2", "504", "0.412000")]),
      ),
      http.get("*/api/communities/:id/people", () =>
        HttpResponse.json({ items: [], total: 0, unlisted_household_members: 0 }),
      ),
    );
    renderAt(`${HOME}/residentes`);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Torre"), "2");

    phone = true;
    act(() => {
      for (const listener of changed) listener();
    });
    expect(await bar()).toBeInTheDocument();
    expect(screen.getByLabelText("Torre")).toHaveValue("2");
  });
});
