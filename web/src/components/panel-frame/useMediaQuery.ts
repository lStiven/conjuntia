import { useSyncExternalStore } from "react";

/** Below this width the panel's menu is the bottom bar (design roadmap 2.1). */
export const NARROW = "(max-width: 1039px)";

/** A phone: cards that pile up go side by side (`Deck`). The same width as the CSS of the phone. */
export const PHONE = "(max-width: 700px)";

function list(query: string): MediaQueryList | null {
  return typeof window.matchMedia === "function" ? window.matchMedia(query) : null;
}

// One subscribe function per query, kept for the page's life: `useSyncExternalStore` subscribes
// again whenever the function changes, and an arrow made on each render would change every time.
const subscribers = new Map<string, (changed: () => void) => () => void>();

function subscriber(query: string): (changed: () => void) => () => void {
  let subscribe = subscribers.get(query);
  if (subscribe === undefined) {
    subscribe = (changed) => {
      const media = list(query);
      media?.addEventListener("change", changed);
      return () => media?.removeEventListener("change", changed);
    };
    subscribers.set(query, subscribe);
  }
  return subscribe;
}

/**
 * Whether a media query matches now, following its changes. Without `matchMedia` (the test
 * environment) it is false, which is the desktop layout.
 */
export function useMediaQuery(query: string): boolean {
  return useSyncExternalStore(
    subscriber(query),
    () => list(query)?.matches ?? false,
    () => false,
  );
}
