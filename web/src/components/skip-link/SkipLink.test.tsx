import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { MAIN_ID, SkipLink } from "./SkipLink";

describe("SkipLink", () => {
  it("is the first thing a keyboard reaches and points at the main content", async () => {
    render(
      <>
        <SkipLink label="Saltar al contenido" />
        <button type="button">Otro</button>
      </>,
    );
    await userEvent.setup().tab();
    const link = screen.getByRole("link", { name: "Saltar al contenido" });
    expect(link).toHaveFocus();
    expect(link).toHaveAttribute("href", `#${MAIN_ID}`);
  });
});
