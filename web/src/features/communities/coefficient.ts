/**
 * Exact arithmetic on the coefficients the backend sends as decimal strings (`"0.412000"`).
 * They are never turned into a JavaScript `number`: each one becomes a `bigint` count of
 * millionths of a percent, so sums and comparisons are exact (web/CLAUDE.md).
 */
const SCALE = 6;
const ONE_PERCENT = 1_000_000n;
const HUNDRED = 100n * ONE_PERCENT;

const DECIMAL = /^(\d+)(?:\.(\d{1,6}))?$/;

/** The value in millionths of a percent, or null when the text is not a plain decimal. */
export function toMillionths(value: string): bigint | null {
  const match = DECIMAL.exec(value);
  if (match === null) {
    return null;
  }
  const whole = match[1] ?? "0";
  const fraction = (match[2] ?? "").padEnd(SCALE, "0");
  return BigInt(whole) * ONE_PERCENT + BigInt(fraction);
}

/** Millionths back to a string with exactly six decimals (`96420000n` is `"96.420000"`). */
export function fromMillionths(value: bigint): string {
  const whole = value / ONE_PERCENT;
  const fraction = (value % ONE_PERCENT).toString().padStart(SCALE, "0");
  return `${whole.toString()}.${fraction}`;
}

/** The sum of the coefficients, or null if any of them is not a plain decimal. */
export function sumCoefficients(values: readonly string[]): string | null {
  let total = 0n;
  for (const value of values) {
    const millionths = toMillionths(value);
    if (millionths === null) {
      return null;
    }
    total += millionths;
  }
  return fromMillionths(total);
}

/** `"0.412000"` as `"0,412000"`, the Colombian decimal comma, without touching the digits. */
export function withComma(value: string): string {
  return value.replace(".", ",");
}

/** How far the total is from 100 %, and whether that is within the community's tolerance. */
export interface Distance {
  /** `"3.580000"`: the absolute gap to 100 %. */
  readonly gap: string;
  readonly below: boolean;
  /** Null when the tolerance is not known (the rules need another permission). */
  readonly withinTolerance: boolean | null;
}

export function distanceToHundred(total: string, tolerance: string | null): Distance | null {
  const totalMillionths = toMillionths(total);
  if (totalMillionths === null) {
    return null;
  }
  const below = totalMillionths < HUNDRED;
  const gap = below ? HUNDRED - totalMillionths : totalMillionths - HUNDRED;
  const allowed = tolerance === null ? null : toMillionths(tolerance);
  return {
    gap: fromMillionths(gap),
    below,
    withinTolerance: allowed === null ? null : gap <= allowed,
  };
}

/** The bar's width as a CSS percentage, capped at 100, built from the digits (no float). */
export function barWidth(total: string): string {
  const millionths = toMillionths(total);
  if (millionths === null) {
    return "0%";
  }
  return `${fromMillionths(millionths > HUNDRED ? HUNDRED : millionths)}%`;
}
