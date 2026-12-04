/** The four state shapes (approved 2026-11-30): a state is never told by color alone. */
const SHAPES = {
  ok: "M7 1a6 6 0 1 0 0 12A6 6 0 0 0 7 1z",
  warn: "M7 1l6.5 11.5h-13z",
  bad: "M4.2 1h5.6L13 4.2v5.6L9.8 13H4.2L1 9.8V4.2z",
  info: "M1 1h12v12H1z",
  /** Not a state of the design system: something that does not exist yet. A hollow square. */
  pending: "M1 1h12v12H1zM3 3v8h8V3z",
} as const;

export type Shape = keyof typeof SHAPES;

export function StateShape({ shape }: { shape: Shape }) {
  return (
    <svg viewBox="0 0 14 14" aria-hidden="true">
      <path d={SHAPES[shape]} fillRule="evenodd" />
    </svg>
  );
}
