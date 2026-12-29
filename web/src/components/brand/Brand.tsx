import "./brand.css";

/** The building of the brand, in a square of the accent. Decoration: the name is beside it. */
export function BrandMark() {
  return (
    <span className="brand-mark" aria-hidden="true">
      <svg viewBox="0 0 24 24">
        <path d="M4 21V9l6-4v16M10 21V3l10 5v13M2 21h20M14 11h2M14 15h2" />
      </svg>
    </span>
  );
}

/**
 * The app opening: what a signed-in route shows while the session comes back after a reload, in
 * place of an empty page. The routes wait 150 ms before
 * showing it, so a quick answer shows only the screen.
 */
export function Opening() {
  return (
    <div className="opening">
      <BrandMark />
      <output className="sr-only">Abriendo Mi Conjunto…</output>
    </div>
  );
}
