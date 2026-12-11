import { useEffect, useRef } from "react";

/**
 * Tells a screen reader that the page changed (WCAG 2.4.2, 2.4.3): sets the document title and
 * moves focus to the page's `<h1>` once, when the screen opens. Attach the returned ref to the
 * heading and give it `tabIndex={-1}` so it can take focus without joining the tab order.
 */
export function usePageHeading(title: string) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const previous = document.title;
    document.title = `${title} · Mi Conjunto`;
    heading.current?.focus({ preventScroll: true });
    return () => {
      document.title = previous;
    };
  }, [title]);
  return heading;
}
