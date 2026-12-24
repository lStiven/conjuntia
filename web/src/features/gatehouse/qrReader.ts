/** The side of the picture that is searched: enough for a phone's screen at arm's length. */
const MAX_SIDE = 720;

export type FrameReader = (video: HTMLVideoElement) => string | null;

/**
 * Loads the QR reader (`qr`, approved by the author 2026-12-23), only when someone scans. The
 * picture never leaves the device: each frame is drawn on a canvas in memory and searched there,
 * the centered square that the frame on the screen shows.
 */
export async function loadReader(): Promise<FrameReader> {
  const { decodeQR } = await import("qr/decode.js");
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d", { willReadFrequently: true });
  if (context === null) {
    throw new Error("This browser cannot read the picture");
  }
  return (video) => {
    const { videoWidth: width, videoHeight: height } = video;
    const square = Math.min(width, height);
    if (square === 0) {
      return null; // no picture yet
    }
    const side = Math.min(square, MAX_SIDE);
    canvas.width = side;
    canvas.height = side;
    const left = (width - square) / 2;
    const top = (height - square) / 2;
    context.drawImage(video, left, top, square, square, 0, 0, side, side);
    try {
      return decodeQR(context.getImageData(0, 0, side, side));
    } catch {
      return null; // the reader throws when it finds no code
    }
  };
}
