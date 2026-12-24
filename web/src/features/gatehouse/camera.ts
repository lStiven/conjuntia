import type { texts } from "./texts";

/** Why there is no picture; each one has its own words. */
export type CameraProblem = keyof typeof texts.scanner.problems;

export class CameraError extends Error {
  readonly problem: CameraProblem;

  constructor(problem: CameraProblem, cause?: unknown) {
    super(`No camera: ${problem}`, { cause });
    this.name = "CameraError";
    this.problem = problem;
  }
}

export interface Camera {
  readonly stream: MediaStream;
  /** Turns the light on or off; null when this camera has none the page may use. */
  readonly torch: ((on: boolean) => Promise<void>) | null;
  readonly stop: () => void;
}

const PROBLEMS: Readonly<Record<string, CameraProblem>> = {
  NotAllowedError: "denied",
  SecurityError: "denied",
  NotFoundError: "missing",
  OverconstrainedError: "missing",
};

function torchOf(track: MediaStreamTrack | undefined): Camera["torch"] {
  // An older Firefox lacks getCapabilities, and TypeScript does not know `torch`.
  if (track === undefined || !("getCapabilities" in track)) {
    return null;
  }
  const capabilities: object = track.getCapabilities();
  if (!("torch" in capabilities) || capabilities.torch !== true) {
    return null;
  }
  return (on) => {
    const light: MediaTrackConstraintSet & { readonly torch: boolean } = { torch: on };
    return track.applyConstraints({ advanced: [light] });
  };
}

/** Opens the back camera (or the only one there is). Rejects with a `CameraError`. */
export async function openCamera(): Promise<Camera> {
  // Browsers leave `mediaDevices` out of a page that is not served over HTTPS.
  if (!("mediaDevices" in navigator)) {
    throw new CameraError("unsupported");
  }
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 } },
    });
  } catch (error) {
    const name = error instanceof Error ? error.name : "";
    throw new CameraError(PROBLEMS[name] ?? "busy", error);
  }
  return {
    stream,
    torch: torchOf(stream.getVideoTracks()[0]),
    stop: () => {
      for (const track of stream.getTracks()) {
        track.stop();
      }
    },
  };
}
