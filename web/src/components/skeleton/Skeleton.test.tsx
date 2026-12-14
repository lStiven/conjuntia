import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Skeleton, SkeletonLines, SkeletonNav, SkeletonPage, SkeletonTable } from "./Skeleton";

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

  it("draws a table with the real header and one grey line per cell, as the loaded table does", () => {
    const { container } = render(
      <SkeletonTable
        wrapClassName="table-wrap"
        rows={4}
        columns={[
          { label: "Torre" },
          { label: "Coeficiente", numeric: true },
          { label: "Acciones", hiddenLabel: true },
        ]}
      />,
    );
    // Hidden from assistive technology (the status region says what loads), yet the header is
    // the real text: it is known before the data arrives.
    expect(container.firstElementChild).toHaveAttribute("aria-hidden", "true");
    expect(container.firstElementChild).toHaveClass("table-wrap");
    const headers = [...container.querySelectorAll("thead th")];
    expect(headers.map((header) => header.textContent)).toEqual([
      "Torre",
      "Coeficiente",
      "Acciones",
    ]);
    expect(headers[1]).toHaveClass("num");
    expect(headers[2]?.querySelector(".sr-only")).not.toBeNull();
    // The same shape as the loaded table: its rows by its columns, one line in each cell.
    const rows = container.querySelectorAll("tbody tr");
    expect(rows).toHaveLength(4);
    for (const row of rows) {
      expect(row.querySelectorAll("td .skeleton-line")).toHaveLength(3);
    }
    expect(rows[0]?.querySelectorAll("td")[1]?.querySelector(".skeleton-end")).not.toBeNull();
  });
});
