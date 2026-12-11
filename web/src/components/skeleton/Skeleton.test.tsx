import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Skeleton, SkeletonLines, SkeletonNav, SkeletonPage } from "./Skeleton";

describe("skeleton", () => {
  it("says once, to assistive technology, what is loading, and hides the placeholders", () => {
    const { container } = render(<SkeletonPage label="Cargando tu conjunto…" cards={2} />);
    expect(screen.getByRole("status")).toHaveTextContent("Cargando tu conjunto…");
    // A busy region may keep its own label from being announced.
    expect(container.querySelector("[aria-busy]")).toBeNull();
    for (const block of container.querySelectorAll(".skeleton")) {
      expect(block).toHaveAttribute("aria-hidden", "true");
    }
    expect(container.querySelectorAll(".skeleton-card")).toHaveLength(2);
  });

  it("takes the size it is given, and fills its line otherwise", () => {
    const { container } = render(
      <>
        <Skeleton width="40%" height="20px" className="extra" />
        <Skeleton />
      </>,
    );
    const [sized, plain] = container.querySelectorAll(".skeleton");
    expect(sized).toHaveStyle({ width: "40%", height: "20px" });
    expect(sized).toHaveClass("extra");
    expect(plain?.getAttribute("style") ?? "").toBe("");
  });

  it("draws a paragraph with a shorter last line, and a single line whole", () => {
    const { container, rerender } = render(<SkeletonLines lines={3} />);
    const lines = container.querySelectorAll(".skeleton");
    expect(lines).toHaveLength(3);
    expect(lines[2]).toHaveStyle({ width: "62%" });
    rerender(<SkeletonLines lines={1} />);
    expect(container.querySelector(".skeleton")).toHaveStyle({ width: "100%" });
  });

  it("stands in for the menu with hidden entries", () => {
    const { container } = render(<SkeletonNav />);
    expect(container.firstElementChild).toHaveAttribute("aria-hidden", "true");
    expect(container.querySelectorAll(".skeleton")).toHaveLength(6);
  });
});
