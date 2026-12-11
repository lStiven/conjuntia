import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  COMMUNITY_PREVIEWS,
  PLATFORM_PREVIEWS,
  PLATFORM_SUMMARY_CARDS,
  SUMMARY_CARDS,
} from "./data";
import { PreviewCardView } from "./PreviewCard";
import { PreviewScreen } from "./PreviewScreen";

const SCREENS = [...Object.values(COMMUNITY_PREVIEWS), ...Object.values(PLATFORM_PREVIEWS)];

describe("preview screens", () => {
  it.each(SCREENS.map((data) => [data.title, data] as const))(
    "draws %s whole, says it is an example and when it comes, and acts on nothing",
    (_title, data) => {
      render(<PreviewScreen screen={data} />);
      expect(screen.getByRole("heading", { level: 1, name: data.title })).toHaveFocus();
      expect(document.title).toBe(`${data.title} · Mi Conjunto`);
      const banner = screen.getByRole("note");
      expect(banner).toHaveTextContent("Vista previa con datos de ejemplo.");
      expect(banner).toHaveTextContent(data.when);
      for (const card of data.cards) {
        expect(screen.getByRole("region", { name: card.title })).toBeInTheDocument();
      }
      // Every control is inert: a preview never sends anything.
      for (const button of screen.queryAllByRole("button")) {
        expect(button).toBeDisabled();
      }
      for (const field of screen.queryAllByRole("textbox")) {
        expect(field).toBeDisabled();
      }
    },
  );

  it("tells the owed share in words, not only with the hatched bar", () => {
    render(<PreviewCardView card={SUMMARY_CARDS.account} sample />);
    const card = screen.getByRole("region", { name: "Estado de cuenta" });
    expect(within(card).getByText("201 unidades al día y 47 con pendientes")).toBeInTheDocument();
    expect(within(card).getByText("Ejemplo")).toBeInTheDocument();
  });

  it("reads a date before the event it belongs to", () => {
    render(<PreviewCardView card={SUMMARY_CARDS.events} />);
    expect(screen.getByText(/14 dic:/)).toBeInTheDocument();
  });

  it("names each table and tells its states by word as well as shape", () => {
    render(<PreviewScreen screen={COMMUNITY_PREVIEWS.solicitudes} />);
    const table = screen.getByRole("table", { name: "Solicitudes abiertas" });
    expect(within(table).getAllByRole("columnheader")).toHaveLength(4);
    expect(within(table).getByText("En proceso")).toBeInTheDocument();
  });

  it("shows a card's aside on a preview screen, where the banner replaces the tag", () => {
    render(<PreviewScreen screen={COMMUNITY_PREVIEWS.reglas} />);
    expect(screen.getByText("Valores de ejemplo")).toBeInTheDocument();
    expect(screen.queryByText("Ejemplo")).not.toBeInTheDocument();
  });

  it("draws every summary card with its tag", () => {
    const cards = [...Object.values(SUMMARY_CARDS), ...Object.values(PLATFORM_SUMMARY_CARDS)];
    for (const card of cards) {
      const { unmount } = render(<PreviewCardView card={card} sample />);
      const region = screen.getByRole("region", { name: card.title });
      expect(within(region).getByText("Ejemplo")).toBeInTheDocument();
      unmount();
    }
  });
});
