import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { PanelNav, type PanelGroup } from "./PanelNav";

// jsdom has no layout: each link says where it "is" through data attributes.
beforeAll(() => {
  for (const name of ["offsetLeft", "offsetTop", "offsetWidth", "offsetHeight"]) {
    Object.defineProperty(HTMLElement.prototype, name, {
      configurable: true,
      get(this: HTMLElement) {
        return Number(this.getAttribute(`data-${name.toLowerCase()}`) ?? 0);
      },
    });
  }
});

afterEach(() => {
  document.body.innerHTML = "";
});

const GROUPS: readonly PanelGroup[] = [
  {
    items: [
      { id: "a", label: "Unidades", icon: "building", ready: true },
      { id: "b", label: "Reglas", icon: "sliders", ready: true },
      { id: "c", label: "Roles", icon: "key", ready: false },
    ],
  },
];

const ROW = { a: 0, b: 44, c: 88 } as const;

function menu(active: string | null) {
  return (
    <PanelNav
      label="Secciones"
      groups={GROUPS}
      soon="Próximo"
      renderLink={(item, label, className) => (
        <a
          href="/entrada"
          className={item.id === active ? `${className} on` : className}
          data-offsettop={String(item.id === "a" ? ROW.a : item.id === "b" ? ROW.b : ROW.c)}
          data-offsetheight="44"
          data-offsetwidth="200"
          data-offsetleft="0"
        >
          {label}
        </a>
      )}
    />
  );
}

describe("tab indicator of the side menu", () => {
  it("sits on the open entry and says nothing is open when none is", async () => {
    const { rerender } = render(menu("a"));
    const nav = screen.getByRole("navigation", { name: "Secciones" });
    await waitFor(() => expect(nav).toHaveAttribute("data-indicator", "on"));
    expect(nav.style.getPropertyValue("--ind-h")).toBe("44px");
    expect(nav.style.getPropertyValue("--ind-w")).toBe("200px");
    rerender(menu(null));
    await waitFor(() => expect(nav).not.toHaveAttribute("data-indicator"));
  });

  it("moves to the entry that becomes open", async () => {
    const { rerender } = render(menu("a"));
    const nav = screen.getByRole("navigation", { name: "Secciones" });
    await waitFor(() => expect(nav.style.getPropertyValue("--ind-y")).toBe("0px"));
    rerender(menu("b"));
    await waitFor(() => expect(nav.style.getPropertyValue("--ind-y")).toBe("44px"));
  });

  it("marks an entry that is not built yet with its own tone", async () => {
    render(menu("c"));
    const nav = screen.getByRole("navigation", { name: "Secciones" });
    await waitFor(() => expect(nav).toHaveAttribute("data-indicator", "soon"));
  });

  it("allows movement only after the first placement was painted", async () => {
    render(menu("a"));
    const nav = screen.getByRole("navigation", { name: "Secciones" });
    expect(nav).toHaveAttribute("data-indicator", "on");
    await waitFor(() => expect(nav).toHaveAttribute("data-ready"));
  });
});
