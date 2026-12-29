import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppearanceControls, PauseButton } from "./AppearanceControls";
import { followTheHour, loadAppearance, setMinuteSource } from "./appearance";
import { momentAt, themeOf } from "./hour";

const NOON = 12 * 60;
const NIGHT = 20 * 60;
const root = document.documentElement;
const shown = () => [root.dataset["moment"], root.dataset["theme"]];
const stored = (key?: string) => localStorage.getItem(key ?? "");
const blocked = () => {
  throw new Error("blocked");
};
const radio = (name: string) => screen.getByRole("radio", { name });

beforeEach(() => {
  setMinuteSource(() => NOON);
  loadAppearance();
});

afterEach(() => {
  setMinuteSource(null);
});

describe("the hour", () => {
  it("decides the colors and the mode while nobody chose", () => {
    expect(shown()).toEqual(["noon", "light"]);
    setMinuteSource(() => NIGHT);
    expect(shown()).toEqual(["night", "dark"]);
  });

  it("is followed while the page is open, until told to stop", () => {
    vi.useFakeTimers();
    try {
      let minute = 18 * 60;
      setMinuteSource(() => minute);
      const stop = followTheHour();
      expect(shown()).toEqual(["dusk", "light"]);
      minute += 1;
      vi.advanceTimersByTime(60_000);
      expect(shown()).toEqual(["night", "dark"]);

      minute = NOON;
      document.dispatchEvent(new Event("visibilitychange"));
      expect(shown()).toEqual(["noon", "light"]);

      stop();
      minute = NIGHT;
      vi.advanceTimersByTime(120_000);
      document.dispatchEvent(new Event("visibilitychange"));
      expect(shown()).toEqual(["noon", "light"]);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("the first paint", () => {
  it("is already in the hour's colors: they only glide from the next frame on", () => {
    vi.useFakeTimers({ toFake: ["requestAnimationFrame"] });
    try {
      delete root.dataset["appearanceReady"];
      loadAppearance();
      expect(root.dataset["appearanceReady"]).toBeUndefined();
      vi.advanceTimersToNextFrame();
      expect(root.dataset["appearanceReady"]).toBe("");
    } finally {
      vi.useRealTimers();
    }
  });

  it("reads the hour of Bogotá from the device's clock", () => {
    vi.useFakeTimers({ toFake: ["Date"], now: Date.UTC(2026, 11, 28, 21, 0) });
    try {
      setMinuteSource(null);
      expect(shown()).toEqual(["dusk", "light"]);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("light or dark", () => {
  it("is the person's choice, remembered on the device and kept at any hour", async () => {
    render(<AppearanceControls />);
    const group = within(screen.getByRole("group", { name: "Apariencia" }));
    expect(group.getAllByRole("radio")).toHaveLength(2);
    expect(radio("Claro")).toBeChecked();

    await userEvent.click(radio("Oscuro"));
    expect(radio("Oscuro")).toBeChecked();
    expect(shown()).toEqual(["noon", "dark"]);

    act(() => {
      setMinuteSource(() => NIGHT);
    });
    await userEvent.click(radio("Claro"));
    expect(shown()).toEqual(["night", "light"]);

    loadAppearance();
    expect(shown()).toEqual(["night", "light"]);
  });

  it.each(["system", "sepia"])("goes back to the hour with a stored %s", (value) => {
    localStorage.setItem("mi-conjunto.theme", value);
    loadAppearance();
    expect(shown()).toEqual(["noon", "light"]);
  });

  it("still works when storage is blocked", async () => {
    const spies = [
      vi.spyOn(Storage.prototype, "getItem").mockImplementation(blocked),
      vi.spyOn(Storage.prototype, "setItem").mockImplementation(blocked),
    ];
    loadAppearance();
    render(<AppearanceControls />);
    await userEvent.click(radio("Oscuro"));
    expect(shown()).toEqual(["noon", "dark"]);
    for (const spy of spies) spy.mockRestore();
  });
});

describe("the landscape's pause", () => {
  it("says what it does now and is remembered on the device", async () => {
    const { unmount } = render(<PauseButton />);
    await userEvent.click(screen.getByRole("button", { name: /^Pausar el movimiento/ }));
    expect(screen.getByRole("button", { name: /^Reanudar el movimiento/ })).toBeInTheDocument();
    unmount();

    loadAppearance();
    render(<PauseButton />);
    await userEvent.click(screen.getByRole("button", { name: /^Reanudar el movimiento/ }));
    expect(screen.getByRole("button", { name: /^Pausar el movimiento/ })).toBeInTheDocument();
  });
});

describe("public/appearance-boot.js", () => {
  // It runs before the app to avoid a flash, so it repeats the key and the hours by hand.
  const boot = readFileSync("public/appearance-boot.js", "utf8");

  /** What the script leaves on <html> at a minute of the day in Bogotá, with this stored. */
  function bootAt(minute: number, getItem: () => string | null) {
    const dataset: Record<string, string> = {};
    const now = Date.UTC(2026, 11, 28, 5, minute); // Bogotá is five hours behind UTC
    runInNewContext(boot, {
      Intl,
      Date: class extends Date {
        constructor() {
          super(now);
        }
      },
      document: { documentElement: { dataset } },
      localStorage: { getItem },
    });
    return dataset;
  }

  it("agrees with the app at every minute of the day", () => {
    for (let minute = 0; minute < 1440; minute += 1) {
      const moment = momentAt(minute);
      expect({ minute, ...bootAt(minute, () => null) }).toEqual({
        minute,
        moment,
        theme: themeOf(moment),
      });
    }
  });

  it("applies the choice the app stored, and nothing it does not know", async () => {
    render(<AppearanceControls />);
    await userEvent.click(radio("Oscuro"));
    expect(bootAt(NOON, stored)).toEqual({ moment: "noon", theme: "dark" });
    expect(bootAt(NOON, () => "system")).toEqual({ moment: "noon", theme: "light" });
  });

  it("leaves it to the hour when storage is blocked", () => {
    expect(bootAt(NIGHT, blocked)).toEqual({ moment: "night", theme: "dark" });
  });
});
