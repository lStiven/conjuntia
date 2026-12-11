import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { usePageHeading } from "./usePageHeading";

function Screen({ title }: { title: string }) {
  const heading = usePageHeading(title);
  return (
    <h1 ref={heading} tabIndex={-1}>
      {title}
    </h1>
  );
}

describe("usePageHeading", () => {
  it("titles the document and moves focus to the heading", () => {
    document.title = "Mi Conjunto";
    render(<Screen title="Unidades" />);
    expect(document.title).toBe("Unidades · Mi Conjunto");
    expect(screen.getByRole("heading", { name: "Unidades" })).toHaveFocus();
  });

  it("puts the previous title back when the screen closes", () => {
    document.title = "Mi Conjunto";
    const { unmount } = render(<Screen title="Unidades" />);
    unmount();
    expect(document.title).toBe("Mi Conjunto");
  });
});
