import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { createAppRouter } from "./router";

describe("router", () => {
  afterEach(() => {
    window.history.replaceState(null, "", "/");
  });

  it("shows the page of the browser's address when no history is given", async () => {
    window.history.replaceState(null, "", "/no-existe");
    render(
      <QueryClientProvider client={new QueryClient()}>
        <RouterProvider router={createAppRouter(new QueryClient())} />
      </QueryClientProvider>,
    );
    expect(await screen.findByRole("heading", { name: "No encontrado" })).toBeInTheDocument();
  });
});
