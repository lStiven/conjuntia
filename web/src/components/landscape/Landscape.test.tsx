import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setMinuteSource, setPaused } from "../appearance/appearance";
import { Landscape } from "./Landscape";

function sunOf(container: HTMLElement): string {
  return container.querySelector<HTMLElement>(".sun")?.style.getPropertyValue("--sun-x") ?? "none";
}

beforeEach(() => {
  setMinuteSource(() => 300);
});

afterEach(() => {
  act(() => {
    setPaused(false);
    setMinuteSource(null);
  });
  vi.unstubAllGlobals();
});

describe("the landscape", () => {
  it("is decoration, and its sun moves with the hour", () => {
    const { container } = render(<Landscape />);
    expect(container.firstChild).toHaveAttribute("aria-hidden", "true");
    expect(sunOf(container)).toBe("66.0cqw");
    act(() => {
      setMinuteSource(() => 690);
    });
    expect(sunOf(container)).toBe("79.0cqw");
  });

  it("stops when paused", () => {
    const { container } = render(<Landscape />);
    expect(container.firstChild).not.toHaveClass("paused");
    act(() => {
      setPaused(true);
    });
    expect(container.firstChild).toHaveClass("paused");
  });

  it("is lines, with no sun nor hills, on a phone", () => {
    vi.stubGlobal("matchMedia", () => ({
      matches: true,
      addEventListener: vi.fn<() => void>(),
      removeEventListener: vi.fn<() => void>(),
    }));
    const { container } = render(<Landscape />);
    expect(container.querySelectorAll(".flow")).toHaveLength(4);
    expect(sunOf(container)).toBe("none");
  });
});
