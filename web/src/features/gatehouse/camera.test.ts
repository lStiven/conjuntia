import { afterEach, describe, expect, it, vi } from "vitest";
import { openCamera } from "./camera";

function track(capabilities?: object) {
  return {
    stop: vi.fn<() => void>(),
    applyConstraints: vi.fn<(constraints: unknown) => Promise<void>>().mockResolvedValue(undefined),
    ...(capabilities === undefined ? {} : { getCapabilities: () => capabilities }),
  };
}

function withDevices(getUserMedia: (constraints: unknown) => Promise<unknown>) {
  vi.stubGlobal("navigator", { mediaDevices: { getUserMedia } });
}

const streamOf = (...tracks: unknown[]) => ({
  getTracks: () => tracks,
  getVideoTracks: () => tracks,
});

afterEach(() => vi.unstubAllGlobals());

describe("opening the camera", () => {
  it("asks for the back camera without sound, and lets it go", async () => {
    const lens = track({ torch: true });
    const ask = vi
      .fn<(constraints: unknown) => Promise<unknown>>()
      .mockResolvedValue(streamOf(lens));
    withDevices(ask);
    const camera = await openCamera();
    expect(ask).toHaveBeenCalledWith({
      audio: false,
      video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 } },
    });
    await camera.torch?.(true);
    expect(lens.applyConstraints).toHaveBeenCalledWith({ advanced: [{ torch: true }] });
    expect(lens.stop).not.toHaveBeenCalled();
    camera.stop();
    expect(lens.stop).toHaveBeenCalledOnce();
  });

  it.each([
    ["has no light", [track({})]],
    ["does not let the light be used", [track({ torch: false })]],
    ["does not say what it can do", [track()]],
    ["gives no track", []],
  ])("offers no light when the camera %s", async (_, tracks) => {
    withDevices(() => Promise.resolve(streamOf(...tracks)));
    expect((await openCamera()).torch).toBeNull();
  });

  it.each([
    ["NotAllowedError", "denied"],
    ["SecurityError", "denied"],
    ["NotFoundError", "missing"],
    ["OverconstrainedError", "missing"],
    ["NotReadableError", "busy"],
  ])("tells a %s as %s", async (name, problem) => {
    withDevices(() => Promise.reject(Object.assign(new Error("x"), { name })));
    await expect(openCamera()).rejects.toMatchObject({ problem });
  });

  it("tells a failure that is not an error as busy", async () => {
    // oxlint-disable-next-line typescript/prefer-promise-reject-errors -- what a broken browser may do.
    withDevices(() => Promise.reject("x"));
    await expect(openCamera()).rejects.toMatchObject({ problem: "busy" });
  });

  it("says when the browser has no cameras to offer", async () => {
    vi.stubGlobal("navigator", {});
    await expect(openCamera()).rejects.toMatchObject({ problem: "unsupported" });
  });
});
