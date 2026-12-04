const PATHS = {
  qr: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h2v2h-2zM18 14h2v6h-4M14 18h2v2",
  box: "M21 8l-9-5-9 5 9 5zM3 8v8l9 5 9-5V8M12 13v8",
  "calendar-check": "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4M9 15l2 2 4-4",
  calendar: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4",
  vote: "M3 20v-2a5 5 0 0 1 5-5h2M16 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM13 20l3 2 5-6",
  bell: "M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0",
  check: "M5 12l5 5 9-10",
  wrench: "M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.4 2.4-2.6-.6-.6-2.6z",
} as const;

export type IconName = keyof typeof PATHS;

/** A decorative line icon in a tinted square; the text next to it carries the meaning. */
export function Icon({ name }: { name: IconName }) {
  return (
    <span className="icon-box" aria-hidden="true">
      <svg viewBox="0 0 24 24">
        <path d={PATHS[name]} />
      </svg>
    </span>
  );
}
