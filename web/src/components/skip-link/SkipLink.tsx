import "./skip-link.css";

/** The id the page's `<main>` carries, so the skip link has somewhere to go. */
export const MAIN_ID = "contenido";

/**
 * First stop for a keyboard user (WCAG 2.4.1): jumps over the header and the side menu to the
 * screen. Invisible until it takes focus.
 */
export function SkipLink({ label }: { label: string }) {
  return (
    <a className="skip-link" href={`#${MAIN_ID}`}>
      {label}
    </a>
  );
}
