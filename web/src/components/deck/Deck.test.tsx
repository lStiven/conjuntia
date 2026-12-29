import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Deck, Slide } from "./Deck";

const WIDTH = 300;
let phone = true;
let watched: Element[] = [];
let resized: () => void = () => undefined;

/** jsdom lays nothing out: each card is one width after the one before, less what was scrolled. */
function layOut() {
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    const track = this.closest(".deck-track");
    const at = track === null ? -1 : [...track.querySelectorAll("[data-slide]")].indexOf(this);
    return new DOMRect(at < 0 ? 0 : at * WIDTH - (track?.scrollLeft ?? 0), 0, WIDTH, 100);
  });
}

beforeEach(() => {
  phone = true;
  watched = [];
  vi.stubGlobal("matchMedia", () => ({
    matches: phone,
    addEventListener: vi.fn<() => void>(),
    removeEventListener: vi.fn<() => void>(),
  }));
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(fit: () => void) {
        resized = fit;
      }
      observe(element: Element) {
        watched.push(element);
      }
      disconnect() {
        watched = [];
      }
    },
  );
  HTMLElement.prototype.scrollTo = vi.fn<() => void>();
  layOut();
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const cards = (names: readonly string[]) =>
  names.map((name) => (
    <Slide key={name} name={name}>
      <p>Tarjeta {name}</p>
    </Slide>
  ));

function trackOf(container: HTMLElement, scrollWidth?: number): HTMLElement {
  const track = container.querySelector<HTMLElement>(".deck-track");
  if (track === null) {
    throw new Error("no track");
  }
  Object.defineProperty(track, "clientWidth", { value: WIDTH });
  Object.defineProperty(track, "scrollWidth", {
    value: scrollWidth ?? WIDTH * track.querySelectorAll("[data-slide]").length,
  });
  return track;
}

const currentName = () =>
  screen
    .getAllByRole("button")
    .filter((mark) => mark.getAttribute("aria-current") === "true")
    .map((mark) => mark.getAttribute("aria-label") ?? mark.textContent);

const matters = (names: readonly string[]) => (
  <Deck label="Asuntos" by="peek">
    {cards(names)}
  </Deck>
);

const parts = (names: readonly string[]) => (
  <Deck label="Unidades" by="tabs">
    {cards(names)}
  </Deck>
);

const grouped = (name: string) => (
  <Deck label="Reglas" by="tabs">
    <div className="deck-group">
      <section data-slide="Asambleas">Primera</section>
      <section data-slide={name}>Segunda</section>
    </div>
  </Deck>
);

describe("a deck of cards", () => {
  it("draws nothing of its own on a wide screen", () => {
    phone = false;
    render(
      <Deck label="Unidades" by="tabs">
        {cards(["Total", "Lista"])}
      </Deck>,
    );
    expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
    expect(screen.getByText("Tarjeta Lista")).toBeInTheDocument();
  });

  it("names every card on a phone, and marks the one a swipe brings", () => {
    const { container } = render(
      <Deck label="Unidades" by="tabs">
        {cards(["Total", "Lista", "Cargar"])}
      </Deck>,
    );
    const marks = within(screen.getByRole("navigation", { name: "Unidades" }));
    expect(marks.getAllByRole("button").map((mark) => mark.textContent)).toEqual([
      "Total",
      "Lista",
      "Cargar",
    ]);
    expect(currentName()).toEqual(["Total"]);
    const track = trackOf(container);
    track.scrollLeft = WIDTH + 20;
    fireEvent.scroll(track);
    expect(currentName()).toEqual(["Lista"]);
    // The deck now follows the height of the card on screen.
    expect(watched.map((slide) => slide.getAttribute("data-slide"))).toEqual(["Lista"]);
  });

  it("brings a card with one tap, for whoever does not swipe", async () => {
    const { container } = render(
      <Deck label="Asuntos" by="peek">
        {cards(["Coeficientes", "Cuentas", "Roles"])}
      </Deck>,
    );
    const track = trackOf(container);
    const scrollTo = vi.fn<(to: ScrollToOptions) => void>();
    Object.defineProperty(track, "scrollTo", { value: scrollTo });
    await userEvent.click(screen.getByRole("button", { name: "Roles" }));
    expect(scrollTo).toHaveBeenCalledWith({ left: 2 * WIDTH });
  });

  it("marks the last card at the end of the row, though the one before still shows", () => {
    const { container } = render(
      <Deck label="Asuntos" by="peek">
        {cards(["Coeficientes", "Cuentas"])}
      </Deck>,
    );
    const track = trackOf(container, WIDTH + 100);
    track.scrollLeft = 100;
    fireEvent.scroll(track);
    expect(currentName()).toEqual(["Cuentas"]);
  });

  it("with tabs is as tall as the card on screen, and follows it", () => {
    let tall = 120;
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockImplementation(() => tall);
    const { container, rerender } = render(parts(["Total", "Lista"]));
    const track = trackOf(container);
    expect(track.style.height).toBe("120px");
    tall = 480;
    resized();
    expect(track.style.height).toBe("480px");
    // Turned sideways it is no longer a phone: the page's own height comes back.
    phone = false;
    rerender(parts(["Total", "Lista"]));
    expect(track.style.height).toBe("");
    expect(watched).toEqual([]);
    expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
  });

  it("leaves the height of cards read one after the other to the page", () => {
    const { container } = render(matters(["Cuentas", "Roles"]));
    expect(trackOf(container).style.height).toBe("");
    expect(watched).toEqual([]);
  });

  it("keeps the name of the card on screen in view", () => {
    vi.spyOn(HTMLElement.prototype, "offsetLeft", "get").mockReturnValue(400);
    vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(100);
    const { container } = render(
      <Deck label="Unidades" by="tabs">
        {cards(["Total", "Lista", "Cargar"])}
      </Deck>,
    );
    const track = trackOf(container);
    const names = screen.getByRole("navigation");
    Object.defineProperty(names, "clientWidth", { value: WIDTH });
    const scrollTo = vi.fn<(to: ScrollToOptions) => void>();
    Object.defineProperty(names, "scrollTo", { value: scrollTo });
    fireEvent.scroll(track); // still on the same card
    expect(scrollTo).not.toHaveBeenCalled();
    track.scrollLeft = WIDTH;
    fireEvent.scroll(track);
    expect(scrollTo).toHaveBeenCalledExactlyOnceWith({ left: 300 });
  });

  it("does not move the dots, which always fit", () => {
    const { container } = render(matters(["Cuentas", "Roles", "Coeficientes"]));
    const track = trackOf(container);
    const scrollTo = vi.fn<(to: ScrollToOptions) => void>();
    Object.defineProperty(screen.getByRole("navigation"), "scrollTo", { value: scrollTo });
    track.scrollLeft = WIDTH;
    fireEvent.scroll(track);
    expect(currentName()).toEqual(["Roles"]);
    expect(scrollTo).not.toHaveBeenCalled();
  });

  it("measures the cards from its own edge, wherever it is on the screen", async () => {
    const { container } = render(matters(["Cuentas", "Roles", "Coeficientes"]));
    const track = trackOf(container);
    const EDGE = 50;
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
      this: HTMLElement,
    ) {
      const at = [...track.querySelectorAll("[data-slide]")].indexOf(this);
      return new DOMRect(EDGE + (at < 0 ? 0 : at * WIDTH - track.scrollLeft), 0, WIDTH, 100);
    });
    const scrollTo = vi.fn<(to: ScrollToOptions) => void>();
    Object.defineProperty(track, "scrollTo", { value: scrollTo });
    track.scrollLeft = 170; // closer to the second card
    fireEvent.scroll(track);
    expect(currentName()).toEqual(["Roles"]);
    await userEvent.click(screen.getByRole("button", { name: "Coeficientes" }));
    expect(scrollTo).toHaveBeenCalledWith({ left: 2 * WIDTH });
  });

  it("stays on the first card when every card fits", () => {
    const { container } = render(matters(["Cuentas", "Roles"]));
    fireEvent.scroll(trackOf(container, WIDTH));
    expect(currentName()).toEqual(["Cuentas"]);
  });

  it("follows a card that changes its name, also when it is not a direct child", async () => {
    const { rerender } = render(grouped("Sorteos"));
    rerender(grouped("Parqueaderos"));
    expect(await screen.findByRole("button", { name: "Parqueaderos" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sorteos" })).not.toBeInTheDocument();
  });

  it("goes back to a card that exists when the one on screen leaves", async () => {
    const { container, rerender } = render(matters(["Cuentas", "Roles", "Coeficientes"]));
    const track = trackOf(container);
    track.scrollLeft = 2 * WIDTH;
    fireEvent.scroll(track);
    expect(currentName()).toEqual(["Coeficientes"]);
    rerender(matters(["Cuentas", "Roles"]));
    await waitFor(() => {
      expect(currentName()).toEqual(["Roles"]);
    });
  });

  it("shows the edge of the next card only when there is one", async () => {
    const { container, rerender } = render(matters(["Cuentas"]));
    const row = container.querySelector(".deck-track");
    expect(row).not.toHaveClass("many");
    rerender(matters(["Cuentas", "Roles"]));
    await waitFor(() => {
      expect(row).toHaveClass("many");
    });
  });

  it("takes no focus while its cards are placeholders", () => {
    const { container, rerender } = render(
      <Deck label="Asuntos" by="peek" waiting>
        {cards(["1", "2"])}
      </Deck>,
    );
    expect(container.firstChild).toHaveAttribute("inert");
    rerender(matters(["Cuentas", "Roles"]));
    expect(container.firstChild).not.toHaveAttribute("inert");
  });

  it("offers no marks for a single card, and follows the cards that come and go", async () => {
    const { rerender } = render(matters(["Cuentas"]));
    expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
    rerender(matters(["Cuentas", "Roles"]));
    expect(await screen.findAllByRole("button")).toHaveLength(2);
    rerender(matters(["Roles"]));
    await waitFor(() => {
      expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
    });
  });
});
