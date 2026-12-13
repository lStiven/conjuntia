import { readFileSync } from "node:fs";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppearanceControls } from "./AppearanceControls";
import {
  DEFAULT_APPEARANCE,
  PALETTES,
  PALETTE_KEY,
  THEMES,
  THEME_KEY,
  getAppearance,
  loadAppearance,
  setPalette,
  setTheme,
} from "./appearance";

function stubSystemNight(night: boolean): void {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: night && query === "(prefers-color-scheme: dark)",
  }));
}

const root = document.documentElement;

beforeEach(() => {
  localStorage.clear();
  loadAppearance();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("appearance", () => {
  it("starts on the system theme and Señal when nothing is stored", () => {
    expect(getAppearance()).toEqual({ theme: "system", palette: "senal" });
    expect(root.dataset["theme"]).toBeUndefined();
    expect(root.dataset["palette"]).toBeUndefined();
  });

  it("restores a stored choice", () => {
    localStorage.setItem("mi-conjunto.theme", "dark");
    localStorage.setItem("mi-conjunto.palette", "violeta");
    loadAppearance();
    expect(root.dataset["theme"]).toBe("dark");
    expect(root.dataset["palette"]).toBe("violeta");
  });

  it("ignores a stored value it does not know", () => {
    localStorage.setItem("mi-conjunto.theme", "sepia");
    localStorage.setItem("mi-conjunto.palette", "neon");
    loadAppearance();
    expect(getAppearance()).toEqual({ theme: "system", palette: "senal" });
  });

  it("still works when storage is blocked", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    loadAppearance();
    await renderOpen();
    await userEvent.click(screen.getByRole("radio", { name: "Noche" }));
    expect(root.dataset["theme"]).toBe("dark");
  });
});

/** Renders the controls with the menu open, as after a click on its button. */
async function renderOpen(): Promise<void> {
  render(<AppearanceControls />);
  await userEvent.click(screen.getByRole("button", { name: "Apariencia: tema y colores" }));
}

describe("AppearanceControls", () => {
  it("picks a theme and remembers it on the device", async () => {
    await renderOpen();
    const group = screen.getByRole("group", { name: "Tema" });
    expect(within(group).getByRole("radio", { name: "Sistema" })).toBeChecked();
    await userEvent.click(within(group).getByRole("radio", { name: "Día" }));

    expect(root.dataset["theme"]).toBe("light");
    expect(localStorage.getItem("mi-conjunto.theme")).toBe("light");
    expect(within(group).getByRole("radio", { name: "Día" })).toBeChecked();
    expect(within(group).getByRole("radio", { name: "Sistema" })).not.toBeChecked();

    await userEvent.click(within(group).getByRole("radio", { name: "Sistema" }));
    expect(root.dataset["theme"]).toBeUndefined();
  });

  it("picks a palette and remembers it on the device", async () => {
    await renderOpen();
    const group = screen.getByRole("group", { name: "Paleta de colores" });
    await userEvent.click(within(group).getByRole("radio", { name: "Petróleo" }));
    expect(within(group).getByRole("radio", { name: "Petróleo" })).toBeChecked();

    expect(root.dataset["palette"]).toBe("petroleo");
    expect(localStorage.getItem("mi-conjunto.palette")).toBe("petroleo");

    await userEvent.click(within(group).getByRole("radio", { name: "Señal" }));
    expect(root.dataset["palette"]).toBeUndefined();
  });

  it("switches from the system's night to day, and back to night", async () => {
    stubSystemNight(true);
    render(<AppearanceControls />);
    const toggle = screen.getByRole("button", { name: "Cambiar entre día y noche" });

    await userEvent.click(toggle);
    expect(root.dataset["theme"]).toBe("light");
    await userEvent.click(toggle);
    expect(root.dataset["theme"]).toBe("dark");
  });

  it("switches from the system's day to night", async () => {
    stubSystemNight(false);
    render(<AppearanceControls />);
    await userEvent.click(screen.getByRole("button", { name: "Cambiar entre día y noche" }));
    expect(root.dataset["theme"]).toBe("dark");
  });

  it("keeps the menu closed until its button is pressed", async () => {
    render(<AppearanceControls />);
    expect(screen.queryByRole("group", { name: "Tema" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Apariencia: tema y colores" }));
    expect(screen.getByRole("group", { name: "Tema" })).toBeVisible();
  });
});

describe("the view transition", () => {
  // jsdom has no View Transitions API: a stand-in that runs the change at once.
  const start = vi.fn<(change: () => void) => void>((change) => {
    change();
  });

  beforeEach(() => {
    stubSystemNight(false);
    start.mockClear();
    Object.defineProperty(document, "startViewTransition", { configurable: true, value: start });
  });

  afterEach(() => {
    Reflect.deleteProperty(document, "startViewTransition");
  });

  it("cross-fades a change of day or night", () => {
    setTheme("dark");
    expect(start).toHaveBeenCalledOnce();
    expect(root.dataset["theme"]).toBe("dark");
  });

  it("applies a change of palette at once, so the page stays usable while choosing", () => {
    setPalette("violeta");
    expect(start).not.toHaveBeenCalled();
    expect(root.dataset["palette"]).toBe("violeta");
  });
});

describe("public/appearance-boot.js", () => {
  // It runs before the app to avoid a flash, so it repeats the keys and values by hand.
  // Vitest runs from web/, where the file lives under public/.
  const boot = readFileSync("public/appearance-boot.js", "utf8");

  it("reads the same storage keys as the app", () => {
    expect(boot).toContain(`"${THEME_KEY}"`);
    expect(boot).toContain(`"${PALETTE_KEY}"`);
  });

  it("knows every theme and palette that is not the default", () => {
    const applied = [
      ...THEMES.filter((theme) => theme !== DEFAULT_APPEARANCE.theme),
      ...PALETTES.filter((palette) => palette !== DEFAULT_APPEARANCE.palette),
    ];
    for (const value of applied) {
      expect(boot).toContain(`=== "${value}"`);
    }
  });
});
