import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { COMMUNITY_ID, ME, STANDING, communityHandlers } from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import { bogotaMinute, momentAt } from "../../components/appearance/hour";
import type { MyStanding } from "../../api/generated/model";
import { setAccessToken } from "../../auth/session";
import { installViewAs } from ".";
import { chooseView, currentView, rememberStanding } from "./state";
import { ViewAs } from "./ViewAs";
import { missingFor, standingAs, type View } from "./views";
import { viewFetch } from "./viewFetch";

const HOME = `/c/${COMMUNITY_ID}`;
const UNIT = { unit_id: "u1", tower: "A", number: "101" } as const;

/** One account with everything: the platform's, administering, and owner of a unit. */
const EVERYTHING: MyStanding = {
  ...STANDING,
  is_platform_administrator: true,
  read_only: true,
  permissions: ["community.configure", "units.manage"],
  relations: [
    { ...UNIT, kind: "owner" },
    { ...UNIT, kind: "household" },
  ],
};
const NOTHING: MyStanding = { ...STANDING, permissions: [], relations: [] };

describe("the standing each view gets", () => {
  it("changes nothing for the real account", () => {
    expect(standingAs("real", EVERYTHING)).toBe(EVERYTHING);
  });

  it("keeps the administrator's permissions and leaves the unit and the platform out", () => {
    expect(standingAs("administrator", EVERYTHING)).toEqual({
      ...EVERYTHING,
      is_platform_administrator: false,
      relations: [],
    });
  });

  it.each(["owner", "tenant", "household"] as const)("makes a %s of each unit, once", (kind) => {
    expect(standingAs(kind, EVERYTHING)).toEqual({
      ...EVERYTHING,
      is_platform_administrator: false,
      read_only: false,
      permissions: [],
      relations: [{ ...UNIT, kind }],
    });
  });

  it("gives the gatehouse its only permission, and a guest none", () => {
    expect(standingAs("gatehouse", EVERYTHING)).toEqual({
      ...NOTHING,
      permissions: ["gatehouse.operate"],
    });
    expect(standingAs("guest", EVERYTHING)).toEqual(NOTHING);
  });

  it("says what the account lacks for a view", () => {
    expect(missingFor("tenant", NOTHING)).toBe("unit");
    expect(missingFor("administrator", NOTHING)).toBe("role");
    expect(missingFor("gatehouse", NOTHING)).toBeNull();
    expect(missingFor("owner", EVERYTHING)).toBeNull();
    expect(missingFor("administrator", EVERYTHING)).toBeNull();
    expect(missingFor("owner", null)).toBeNull();
  });
});

async function menuAs(view: View) {
  chooseView(view);
  renderAt(HOME);
  return within(await screen.findByRole("navigation", { name: "Secciones del conjunto" }));
}

const isPlatform = async (): Promise<unknown> => (await window.fetch("/api/identity/me")).json();

describe("the app under a view", () => {
  let original: typeof fetch;

  beforeEach(() => {
    original = window.fetch; // the tests' own API, installed before each test
    window.fetch = viewFetch(original);
    setAccessToken("token-1");
    server.use(
      http.get("*/api/identity/me", () =>
        HttpResponse.json({ ...ME, is_platform_administrator: true }),
      ),
      ...communityHandlers(EVERYTHING),
    );
  });

  afterEach(() => {
    window.fetch = original;
  });

  it("shows an administrator their sections and no unit of their own", async () => {
    const menu = await menuAs("administrator");
    expect(menu.getByRole("link", { name: "Unidades" })).toBeInTheDocument();
    expect(menu.queryByRole("link", { name: "Visitantes" })).not.toBeInTheDocument();
  });

  it("shows a household member their unit, never visitors or the administration", async () => {
    const menu = await menuAs("household");
    expect(menu.getByRole("link", { name: "Mi unidad" })).toBeInTheDocument();
    expect(menu.queryByRole("link", { name: "Visitantes" })).not.toBeInTheDocument();
    expect(menu.queryByRole("link", { name: "Unidades" })).not.toBeInTheDocument();
  });

  it("shows the real account everything it has", async () => {
    const menu = await menuAs("real");
    expect(menu.getByRole("link", { name: "Unidades" })).toBeInTheDocument();
    expect(menu.getByRole("link", { name: "Visitantes" })).toBeInTheDocument();
  });

  it("answers a guest as the backend answers whoever is in no community", async () => {
    server.use(
      http.get("*/api/me/communities", () =>
        HttpResponse.json({ communities: [{ community_id: COMMUNITY_ID, name: "Torres" }] }),
      ),
    );
    chooseView("guest");
    const mine = await window.fetch("/api/me/communities");
    expect(await mine.json()).toEqual({ communities: [] });
    expect((await window.fetch(`/api/communities/${COMMUNITY_ID}`)).status).toBe(404);
    expect((await window.fetch(`/api/communities/${COMMUNITY_ID}/me`)).status).toBe(404);
  });

  it("hides the platform from every view but the real one", async () => {
    expect(await isPlatform()).toMatchObject({ is_platform_administrator: true });
    chooseView("owner");
    expect(await isPlatform()).toMatchObject({ is_platform_administrator: false });
  });

  it("passes a refusal through, whatever the view", async () => {
    server.use(
      http.get("*/api/communities/:id/me", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    chooseView("owner");
    expect((await window.fetch(`/api/communities/${COMMUNITY_ID}/me`)).status).toBe(401);
  });
});

describe("the switcher", () => {
  it("opens the start of the community as the chosen role, and keeps it for the tab", async () => {
    rememberStanding(COMMUNITY_ID, EVERYTHING);
    const open = vi.fn<(path: string) => void>();
    render(<ViewAs open={open} />);
    const user = userEvent.setup();
    await user.click(screen.getByText("Ver como: Mi cuenta"));
    await user.click(screen.getByRole("button", { name: /^Arrendatario/ }));
    expect(open).toHaveBeenLastCalledWith(HOME);
    expect(currentView()).toBe("tenant");
    // A guest is in no community: their start is the picker.
    await user.click(screen.getByRole("button", { name: /^Invitado/ }));
    expect(open).toHaveBeenLastCalledWith("/inicio");
  });

  it("explains a view the account cannot lend itself to", async () => {
    render(<ViewAs open={vi.fn<(path: string) => void>()} />);
    act(() => {
      rememberStanding(COMMUNITY_ID, NOTHING);
    });
    await userEvent.click(screen.getByText("Ver como: Mi cuenta"));
    expect(screen.getByRole("button", { name: /no administra este conjunto/ })).toBeDisabled();
    expect(
      screen.getByRole("button", { name: /^Propietario.*no tiene una unidad/ }),
    ).toBeDisabled();
    expect(screen.getByRole("button", { name: /^Portería/ })).toBeEnabled();
  });

  it("starts at the picker before any community was opened", () => {
    expect(chooseView("owner")).toBe("/inicio");
  });

  it("shows the app at another hour, and goes back to the clock", async () => {
    render(<ViewAs open={vi.fn<(path: string) => void>()} />);
    await userEvent.click(screen.getByText("Ver como: Mi cuenta"));
    const { dataset } = document.documentElement;
    fireEvent.change(screen.getByRole("slider"), { target: { value: "1200" } });
    expect(screen.getByRole("status")).toHaveTextContent("20:00");
    expect(dataset["moment"]).toBe("night");
    await userEvent.click(screen.getByRole("button", { name: "Ahora" }));
    expect(dataset["moment"]).toBe(momentAt(bogotaMinute(new Date())));
  });

  it("installs itself next to the app", async () => {
    const original = window.fetch;
    act(() => {
      installViewAs();
    });
    expect(await screen.findByText("Ver como: Mi cuenta")).toBeInTheDocument();
    expect(window.fetch).not.toBe(original);
    window.fetch = original;
  });
});
