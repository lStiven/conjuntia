import "./line-icon.css";

/** A small drawing in lines, the color of its text. It only accompanies words. */
export function LineIcon({ d }: { d: string }) {
  return (
    <svg className="line-icon" viewBox="0 0 24 24" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}
