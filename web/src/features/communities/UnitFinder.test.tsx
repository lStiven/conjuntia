import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { COMMUNITY_ID, STANDING, communityHandlers, unitBody } from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import { setAccessToken } from "../../auth/session";

const PEOPLE = `/c/${COMMUNITY_ID}/residentes`;
const ACCOUNT = `/c/${COMMUNITY_ID}/estado-de-cuenta`;
const UNITS = [
  unitBody("A", "504", "1.000000"),
  unitBody("B", "101", "1.000000"),
  unitBody("B", "504", "1.000000"),
];
const LABEL = "Buscar una unidad";

afterEach(() => {
  vi.unstubAllGlobals();
});

function onPhone() {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: true,
    media: query,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {
        return undefined;
      }
      disconnect() {
        return undefined;
      }
    },
  );
}

function open(page: string, units: unknown[] = UNITS) {
  setAccessToken("token-1");
  server.use(
    ...communityHandlers({ ...STANDING, permissions: ["units.manage"] }),
    http.get("*/api/communities/:id/units", () => HttpResponse.json(units)),
    http.get("*/api/communities/:id/account-status/units/:unit/items", () => HttpResponse.json([])),
  );
  return renderAt(page);
}

const field = () => screen.findByRole("searchbox", { name: LABEL });
const list = () => screen.queryByRole("list", { name: "Unidades encontradas" });

const trigger = () => screen.findByRole("button", { name: `${LABEL}. Torre o número, ej.: B 101` });

describe("the way to a unit, on a wide screen", () => {
  it("shows what there is when the field is pressed, not before, and links each unit", async () => {
    open(PEOPLE);
    const user = userEvent.setup();
    const input = await field();
    input.focus();
    expect(list()).not.toBeInTheDocument();
    await user.click(input);
    expect(screen.getByRole("radio", { name: "Torre B" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Torre B 504" })).toHaveAttribute(
      "href",
      `/c/${COMMUNITY_ID}/unidades/${unitBody("B", "504", "1").id}`,
    );
  });

  it("opens with the keyboard, and closes with Escape or when the person goes elsewhere", async () => {
    open(PEOPLE);
    const user = userEvent.setup();
    const input = await field();
    input.focus();
    await user.keyboard("{ArrowDown}");
    expect(list()).toBeInTheDocument();
    await user.keyboard("{Tab}{Escape}");
    expect(list()).not.toBeInTheDocument();
    expect(input).toHaveFocus();
    await user.type(input, "5");
    expect(list()).toBeInTheDocument();
    await user.click(screen.getByRole("heading", { level: 1 }));
    expect(list()).not.toBeInTheDocument();
  });

  it("does not guess with Enter while several units match", async () => {
    const { router } = open(PEOPLE);
    const user = userEvent.setup();
    await user.type(await field(), "504{Enter}");
    expect(
      within(await screen.findByRole("list", { name: "Unidades encontradas" })).getAllByRole(
        "link",
      ),
    ).toHaveLength(2);
    expect(router.state.location.pathname).toBe(PEOPLE);
  });

  it("opens with Enter the only unit left, half typed", async () => {
    open(ACCOUNT);
    await userEvent.setup().type(await field(), "b 1{Enter}");
    expect(await screen.findByRole("heading", { name: "Torre B, apto 101" })).toBeInTheDocument();
  });

  it("stays closed when the person only passes through the field with the keyboard", async () => {
    open(PEOPLE);
    (await field()).focus();
    await userEvent.setup().keyboard("{Shift}{Tab}");
    expect(list()).not.toBeInTheDocument();
  });

  it("opens the unit typed whole although others start like it", async () => {
    open(ACCOUNT, [unitBody("", "10", "1"), unitBody("", "1", "1")]);
    await userEvent.setup().type(await field(), "1{Enter}");
    expect(await screen.findByRole("heading", { name: "Unidad 1" })).toBeInTheDocument();
  });

  it("hands over the unit pressed, closes and is ready for the next one", async () => {
    open(ACCOUNT);
    const user = userEvent.setup();
    const input = await field();
    await user.type(input, "b 1");
    await user.click(screen.getByRole("button", { name: "Torre B 101" }));
    expect(await screen.findByRole("heading", { name: "Torre B, apto 101" })).toBeInTheDocument();
    expect(list()).not.toBeInTheDocument();
    expect(input).toHaveValue("");
    expect(input).toHaveFocus();
  });
});

describe("the way to a unit, on a phone", () => {
  it("opens over the screen without asking for the keyboard, and gives the focus back", async () => {
    onPhone();
    open(ACCOUNT);
    const user = userEvent.setup();
    expect(await trigger()).toHaveAttribute("aria-haspopup", "dialog");
    expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
    await user.click(await trigger());
    const sheet = within(screen.getByRole("dialog", { name: LABEL }));
    expect(sheet.getByRole("searchbox", { name: LABEL })).not.toHaveFocus();
    expect(sheet.getAllByRole("button", { name: /^Torre [AB] \d/ })).toHaveLength(3);
    await user.click(sheet.getByRole("button", { name: "Cerrar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(await trigger()).toHaveFocus();
  });

  it("closes with the unit chosen, by pressing it or with Enter", async () => {
    onPhone();
    open(ACCOUNT);
    const user = userEvent.setup();
    await user.click(await trigger());
    await user.click(screen.getByRole("button", { name: "Torre B 504" }));
    expect(await screen.findByRole("heading", { name: "Torre B, apto 504" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await user.click(await trigger());
    await user.type(await field(), "a504{Enter}");
    expect(await screen.findByRole("heading", { name: "Torre A, apto 504" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("leads to the unit's page from Residentes", async () => {
    onPhone();
    const { router } = open(PEOPLE);
    server.use(
      http.get("*/api/communities/:id/units/:unit", () => HttpResponse.json(UNITS[0])),
      http.get("*/api/communities/:id/units/:unit/relations", () => HttpResponse.json([])),
      http.get("*/api/communities/:id/units/:unit/coefficient-changes", () =>
        HttpResponse.json([]),
      ),
      http.get("*/api/communities/:id/account-status/units/:unit/standing", () =>
        HttpResponse.json({ unit_id: "x", in_good_standing: true, open_items: [] }),
      ),
    );
    const user = userEvent.setup();
    await user.click(await trigger());
    expect(screen.getByRole("link", { name: "Torre B 101" })).toBeInTheDocument();
    await user.type(await field(), "504 a{Enter}");
    await waitFor(() =>
      expect(router.state.location.pathname).toBe(
        `/c/${COMMUNITY_ID}/unidades/${unitBody("A", "504", "1").id}`,
      ),
    );
  });

  it("shows fifteen units at a time in the Unidades screen", async () => {
    onPhone();
    open(
      `/c/${COMMUNITY_ID}/unidades`,
      Array.from({ length: 40 }, (_, index) => unitBody("A", String(index + 100), "1.000000")),
    );
    expect(await screen.findByText("1 a 15 de 40")).toBeInTheDocument();
  });
});
