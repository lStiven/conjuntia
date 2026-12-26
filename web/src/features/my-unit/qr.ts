import { encode } from "uqr";
import type { VisitCredential } from "./visits";

/** Blank modules around the code: the QR standard asks for four, and scanners rely on them. */
const QUIET = 4;

export interface QrDrawing {
  /** The side, in modules, with the blank margin. */
  readonly size: number;
  /** An SVG path with one unit square per dark module; a canvas draws the same path. */
  readonly path: string;
}

/** The drawing of a token as the gate's scanner reads it: the token itself, nothing around it. */
export function drawQr(token: string): QrDrawing {
  const { data, size } = encode(token, { ecc: "M", border: QUIET });
  const path = data
    .flatMap((row, y) =>
      row.flatMap((dark, x) => (dark ? [`M${String(x)} ${String(y)}h1v1h-1z`] : [])),
    )
    .join("");
  return { size, path };
}

/** Six digits as they are read aloud: "482 913", never cut between two lines. */
export const groupDigits = (digits: string) => `${digits.slice(0, 3)}\u00a0${digits.slice(3)}`;

/** Room under the QR for the digits, and their size, in modules. */
const CAPTION = 8;
const CAPTION_SIZE = 6;

/** Whole pixels per module, so the picture has no blurred edges. */
const SCALE = 16;

/**
 * The code as a PNG to send, with its digits under it for a gate whose camera fails: always black
 * on white, whatever the theme. Rejects if it cannot.
 */
export function qrImage(code: VisitCredential, fileName: string): Promise<File> {
  const { size, path } = drawQr(code.token);
  const canvas = document.createElement("canvas");
  canvas.width = size * SCALE;
  canvas.height = (size + CAPTION) * SCALE;
  const context = canvas.getContext("2d");
  if (context === null) {
    return Promise.reject(new Error("This browser cannot draw the image"));
  }
  context.fillStyle = "#fff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.scale(SCALE, SCALE);
  context.fillStyle = "#000";
  // oxlint-disable-next-line unicorn/no-array-fill-with-reference-type -- a canvas, not an array.
  context.fill(new Path2D(path));
  context.font = `700 ${String(CAPTION_SIZE)}px sans-serif`;
  context.textAlign = "center";
  context.fillText(groupDigits(code.digits), size / 2, size + CAPTION_SIZE / 2);
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => {
      if (blob === null) {
        reject(new Error("This browser cannot make the image"));
      } else {
        resolve(new File([blob], fileName, { type: "image/png" }));
      }
    }, "image/png");
  });
}

/** Whether this device can hand an image to another app (a phone, usually). */
export function canShareImages(): boolean {
  const probe = new File([], "codigo.png", { type: "image/png" });
  return typeof navigator.canShare === "function" && navigator.canShare({ files: [probe] });
}

/** Saves a file on the device, as a link with `download` does. */
export function saveFile(file: File): void {
  const url = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = url;
  link.download = file.name;
  link.click();
  URL.revokeObjectURL(url);
}
