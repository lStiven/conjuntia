import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderAt } from "../../tests/render";

describe("routes", () => {
  it("shows the home page at /", async () => {
    renderAt("/");
    expect(
      await screen.findByRole("heading", { name: "Bienvenido a Mi Conjunto" }),
    ).toBeInTheDocument();
  });

  it("shows not found for an unknown path", async () => {
    renderAt("/no-existe");
    expect(await screen.findByRole("heading", { name: "No encontrado" })).toBeInTheDocument();
  });
});
