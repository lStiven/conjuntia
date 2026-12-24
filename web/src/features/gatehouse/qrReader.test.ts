import { encode } from "uqr";
import { afterEach, describe, expect, it, vi } from "vitest";
import { loadReader } from "./qrReader";

const SCALE = 6;
const TOKEN = "AAAAAAAAQACAAAAAAAAA0c1hY2VfYV9zaWduYXR1cmU";

type Picture = Pick<ImageData, "data" | "width" | "height">;

/** The pixels of a code as the resident's phone shows it: black on white, with its margin. */
function pictureOf(text: string): Picture {
  const { data, size } = encode(text, { ecc: "M", border: 4 });
  const side = size * SCALE;
  const pixels = new Uint8ClampedArray(side * side * 4).fill(255);
  for (let pixel = 0; pixel < side * side; pixel += 1) {
    const row = data[Math.floor(pixel / side / SCALE)];
    if (row?.[Math.floor((pixel % side) / SCALE)] === true) {
      pixels.fill(0, pixel * 4, pixel * 4 + 3);
    }
  }
  return { data: pixels, width: side, height: side };
}

function withCanvas(picture: Picture | null) {
  const drawImage = vi.fn<(...args: unknown[]) => void>();
  const context = picture === null ? null : { drawImage, getImageData: () => picture };
  // jsdom draws nothing: the canvas is given the picture the camera would have left on it.
  Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
    configurable: true,
    value: () => context,
  });
  return drawImage;
}

function videoOf(videoWidth: number, videoHeight: number): HTMLVideoElement {
  return Object.defineProperties(document.createElement("video"), {
    videoWidth: { value: videoWidth },
    videoHeight: { value: videoHeight },
  });
}

const original = Object.getOwnPropertyDescriptor(HTMLCanvasElement.prototype, "getContext");

afterEach(() => {
  Object.defineProperty(HTMLCanvasElement.prototype, "getContext", original ?? {});
});

describe("reading a code from the camera's picture", () => {
  it("reads the code a resident's screen draws, from the centered square", async () => {
    const drawImage = withCanvas(pictureOf(TOKEN));
    const read = await loadReader();
    const video = videoOf(1280, 720);
    expect(read(video)).toBe(TOKEN);
    expect(drawImage).toHaveBeenCalledWith(video, 280, 0, 720, 720, 0, 0, 720, 720);
  });

  it("makes a large picture smaller, held upright too", async () => {
    const drawImage = withCanvas(pictureOf(TOKEN));
    const read = await loadReader();
    const video = videoOf(1080, 1920);
    read(video);
    expect(drawImage).toHaveBeenCalledWith(video, 0, 420, 1080, 1080, 0, 0, 720, 720);
  });

  it("says nothing when there is no code, or no picture yet", async () => {
    const blank = new Uint8ClampedArray(200 * 200 * 4).fill(255);
    const drawImage = withCanvas({ data: blank, width: 200, height: 200 });
    const read = await loadReader();
    expect(read(videoOf(200, 200))).toBeNull();
    drawImage.mockClear();
    expect(read(videoOf(0, 0))).toBeNull();
    expect(drawImage).not.toHaveBeenCalled();
  });

  it("fails when the browser cannot read a picture", async () => {
    withCanvas(null);
    await expect(loadReader()).rejects.toThrow("cannot read the picture");
  });
});
