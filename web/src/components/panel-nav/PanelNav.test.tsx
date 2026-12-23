import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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

function menuWithComing(active: string) {
  return (
    <PanelNav
      label="Secciones"
      activeId={active}
      groups={[
        { items: [{ id: "a", label: "Unidades", icon: "building", ready: true }] },
        {
          title: "Próximamente",
          collapsedNote: "Con datos de ejemplo.",
          items: [{ id: "c", label: "Portería", icon: "shield", ready: false }],
        },
      ]}
      soon="Próximo"
      renderLink={(item, label, className) => (
        <a href="/entrada" className={item.id === active ? `${className} on` : className}>
          {label}
        </a>
      )}
    />
  );
}

describe("a group closed until asked", () => {
  it("opens and closes, with its count and its sentence", async () => {
    render(menuWithComing("a"));
    const user = userEvent.setup();
    const toggle = screen.getByRole("button", { name: "Próximamente 1" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("link", { name: /Portería/ })).not.toBeInTheDocument();
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("link", { name: /Portería/ })).toBeVisible();
    expect(screen.getByText("Con datos de ejemplo.")).toBeVisible();
    await user.click(toggle);
    expect(screen.queryByRole("link", { name: /Portería/ })).not.toBeInTheDocument();
  });

  it("is open on one of its own screens, and marks nothing once it is closed there", async () => {
    render(menuWithComing("c"));
    const nav = screen.getByRole("navigation", { name: "Secciones" });
    expect(screen.getByRole("link", { name: /Portería/ })).toBeVisible();
    await waitFor(() => expect(nav).toHaveAttribute("data-indicator", "soon"));
    await userEvent.setup().click(screen.getByRole("button", { name: /Próximamente/ }));
    await waitFor(() => expect(nav).not.toHaveAttribute("data-indicator"));
  });
});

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

  it("lists every entry as a link, and says in words which ones are coming", () => {
    render(menu("a"));
    const nav = screen.getByRole("navigation", { name: "Secciones" });
    expect(within(nav).getByRole("link", { name: "Unidades" })).toHaveClass("on");
    expect(within(nav).getByRole("link", { name: "Reglas" })).not.toHaveClass("on");
    // The entry not built yet is read as such, not only drawn dimmed.
    expect(within(nav).getByRole("link", { name: /Roles.*\(Próximo\)/ })).toBeInTheDocument();
  });

  it("places the indicator again when a font arrives late and changes the widths", async () => {
    const fonts = new EventTarget();
    Object.defineProperty(document, "fonts", { configurable: true, value: fonts });
    try {
      render(menu("a"));
      const nav = screen.getByRole("navigation", { name: "Secciones" });
      await waitFor(() => expect(nav.style.getPropertyValue("--ind-w")).toBe("200px"));
      // The same link, now wider: nothing resized the menu, only the font changed.
      screen.getByRole("link", { name: "Unidades" }).setAttribute("data-offsetwidth", "230");
      fonts.dispatchEvent(new Event("loadingdone"));
      await waitFor(() => expect(nav.style.getPropertyValue("--ind-w")).toBe("230px"));
    } finally {
      Reflect.deleteProperty(document, "fonts");
    }
  });

  it("allows movement only after the first placement was painted", async () => {
    render(menu("a"));
    const nav = screen.getByRole("navigation", { name: "Secciones" });
    expect(nav).toHaveAttribute("data-indicator", "on");
    await waitFor(() => expect(nav).toHaveAttribute("data-ready"));
  });
});
