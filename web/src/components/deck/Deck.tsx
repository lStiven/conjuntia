import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { PHONE, useMediaQuery } from "../panel-frame/useMediaQuery";
import "./deck.css";

export interface DeckProps {
  /** What the group is, for assistive technology ("Asuntos por resolver"). */
  readonly label: string;
  /**
   * How a phone says there is more. `peek`: the edge of the next card shows, with one dot per card
   * under them, for cards read one after the other. `tabs`: the name of every card above them, for
   * the parts of a working screen.
   */
  readonly by: "peek" | "tabs";
  /** The cards are placeholders of what is loading: nothing in them, nor their marks, takes the focus. */
  readonly waiting?: boolean;
  readonly children: ReactNode;
}

interface Card {
  readonly name: string;
  readonly element: HTMLElement;
}

const cardsOf = (track: HTMLElement): readonly Card[] =>
  [...track.querySelectorAll<HTMLElement>("[data-slide]")].map((element) => ({
    name: element.dataset["slide"] ?? "",
    element,
  }));

const same = (a: readonly Card[], b: readonly Card[]) =>
  a.length === b.length &&
  a.every((card, index) => card.element === b[index]?.element && card.name === b[index].name);

/** The card at the left edge; at the end of the track, the last one, which may not reach it. */
function shownIn(track: HTMLElement, cards: readonly Card[]): number {
  if (track.scrollLeft > 0 && track.scrollLeft + track.clientWidth >= track.scrollWidth - 2) {
    return cards.length - 1;
  }
  const from = track.getBoundingClientRect().left;
  const away = cards.map(({ element }) => Math.abs(element.getBoundingClientRect().left - from));
  return Math.max(0, away.indexOf(Math.min(...away)));
}

/**
 * Cards that a phone shows side by side, one swipe apart, instead of one under the other (decided
 * by the author 2026-12-29). On a wider screen it draws nothing of its own: the cards keep the
 * layout of their screen. The swipe is the browser's own scroll (`scroll-snap`), nothing moves by
 * itself, and every card is also one tap away. A card is a `Slide`, or any element with
 * `data-slide`; the boxes between it and the deck carry the class `deck-group`.
 */
export function Deck({ label, by, waiting = false, children }: DeckProps) {
  const phone = useMediaQuery(PHONE);
  const track = useRef<HTMLDivElement>(null);
  const tabs = useRef<HTMLElement>(null);
  const [cards, setCards] = useState<readonly Card[]>([]);
  const [current, setCurrent] = useState(0);
  const shown = Math.min(current, Math.max(cards.length - 1, 0));

  // The cards depend on what loaded and on what the person may see, so they are read from the page
  // and read again whenever it changes.
  useLayoutEffect(() => {
    const row = track.current;
    if (!phone || row === null) {
      return undefined;
    }
    const read = () => {
      const found = cardsOf(row);
      setCards((known) => (same(known, found) ? known : found));
    };
    read();
    const watch = new MutationObserver(read);
    watch.observe(row, { childList: true, subtree: true, attributeFilter: ["data-slide"] });
    return () => watch.disconnect();
  }, [phone]);

  // With tabs the deck is as tall as the card on screen, so a short one leaves no empty page.
  const card = cards[shown]?.element;
  useLayoutEffect(() => {
    const row = track.current;
    if (!phone || by !== "tabs" || row === null || card === undefined) {
      return undefined;
    }
    const fit = () => {
      row.style.height = `${card.offsetHeight.toString()}px`;
    };
    fit();
    const watch = new ResizeObserver(fit);
    watch.observe(card);
    return () => watch.disconnect();
  }, [phone, by, card]);

  // A phone turned sideways may stop being one: the height goes back to the page's own.
  useLayoutEffect(() => {
    if (!phone && track.current !== null) {
      track.current.style.height = "";
    }
  }, [phone]);

  function onSwipe(row: HTMLElement) {
    const index = shownIn(row, cards);
    const names = tabs.current;
    const tab = names?.children[index];
    if (index !== shown && by === "tabs" && names !== null && tab instanceof HTMLElement) {
      // The name of the card on screen stays in view, also when the names do not fit.
      names.scrollTo({ left: tab.offsetLeft - (names.clientWidth - tab.offsetWidth) / 2 });
    }
    setCurrent(index);
  }

  function go(to: HTMLElement) {
    const row = track.current;
    if (row !== null) {
      // Smooth or not: `scroll-behavior` in deck.css.
      // `scrollTo`, not `scrollBy`: a move by a distance stops at the first card it passes.
      const away = to.getBoundingClientRect().left - row.getBoundingClientRect().left;
      row.scrollTo({ left: row.scrollLeft + away });
    }
  }

  const marks = phone && cards.length > 1 && (
    <nav ref={tabs} className={`deck-${by}`} aria-label={label}>
      {cards.map(({ name, element }, index) => (
        <button
          key={name}
          type="button"
          aria-label={by === "peek" ? name : undefined}
          aria-current={index === shown}
          onClick={() => go(element)}
        >
          {by === "tabs" && name}
        </button>
      ))}
    </nav>
  );
  return (
    <div className="deck" inert={waiting}>
      {by === "tabs" && marks}
      <div
        ref={track}
        className={`deck-track by-${by}${cards.length > 1 ? " many" : ""}`}
        onScroll={(event) => onSwipe(event.currentTarget)}
      >
        {children}
      </div>
      {by === "peek" && marks}
    </div>
  );
}

/** One card of a deck. Its name is its tab, or what its dot says. */
export function Slide({ name, children }: { readonly name: string; readonly children: ReactNode }) {
  return (
    <div className="slide" data-slide={name}>
      {children}
    </div>
  );
}
