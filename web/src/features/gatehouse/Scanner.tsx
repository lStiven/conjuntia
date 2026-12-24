import { useEffect, useEffectEvent, useRef, useState } from "react";
import { NavIcon } from "../../components/panel-nav/NavIcon";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { CameraError, openCamera, type Camera, type CameraProblem } from "./camera";
import type { Direction } from "./crossing";
import { Notice } from "./parts";
import { loadReader, type FrameReader } from "./qrReader";
import { texts } from "./texts";

const t = texts.scanner;

/** Between two looks at the picture: quick for a person, light for the battery. */
const PAUSE_MS = 120;

interface ScannerProps {
  readonly direction: Direction;
  /** The text of the first code read; it is told once. */
  readonly onRead: (code: string) => void;
  readonly onWithoutCode: () => void;
  readonly onCancel: () => void;
}

/** Screen 3.2, "Escanear" (mockup "MC · 11"): the camera and, without one, what to do instead. */
export function Scanner({ direction, onRead, onWithoutCode, onCancel }: ScannerProps) {
  const [attempt, setAttempt] = useState(0);
  const [problem, setProblem] = useState<CameraProblem | null>(null);
  const title = texts.door[direction];
  const heading = usePageHeading(title);
  return (
    <section className="door-full door-cam">
      <button
        type="button"
        className="cam-button cam-back"
        aria-label={texts.back}
        onClick={onCancel}
      >
        <NavIcon name="close" />
      </button>
      <h1 ref={heading} tabIndex={-1}>
        {title}
      </h1>
      {problem === null ? (
        <Viewfinder key={attempt} onRead={onRead} onProblem={setProblem} />
      ) : (
        <div className="cam-problem">
          <Notice shape="warn" alert>
            {t.problems[problem]}
          </Notice>
          <p>{direction === "in" ? t.withoutIn : t.withoutOut}</p>
          <button
            type="button"
            className="btn cam-wide"
            onClick={() => {
              setProblem(null);
              setAttempt(attempt + 1);
            }}
          >
            {t.again}
          </button>
        </div>
      )}
      <button type="button" className="btn cam-wide cam-end" onClick={onWithoutCode}>
        {problem === null ? t.unreadable : texts.door[direction === "in" ? "guestIn" : "guestOut"]}
      </button>
    </section>
  );
}

function Viewfinder({
  onRead,
  onProblem,
}: {
  onRead: (code: string) => void;
  onProblem: (problem: CameraProblem) => void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const [camera, setCamera] = useState<Camera | null>(null);
  const [lit, setLit] = useState(false);
  const read = useEffectEvent(onRead);
  const fail = useEffectEvent((error: unknown) => {
    onProblem(error instanceof CameraError ? error.problem : "reader");
  });

  useEffect(() => {
    let open: Camera | null = null;
    let timer: number | undefined;
    let left = false;
    const gone = () => left;

    function look(reader: FrameReader, picture: HTMLVideoElement) {
      const code = reader(picture);
      if (code === null || code === "") {
        timer = window.setTimeout(() => look(reader, picture), PAUSE_MS);
      } else {
        read(code);
      }
    }

    async function start(picture: HTMLVideoElement) {
      const reading = loadReader();
      // Its failure is told below, after the camera's: never an unhandled rejection.
      reading.catch(() => undefined);
      open = await openCamera();
      if (gone()) {
        open.stop();
        return;
      }
      setCamera(open);
      picture.srcObject = open.stream;
      // `autoPlay` starts it; a refusal to play only means there is no picture to read yet.
      const reader = await reading;
      if (!gone()) {
        look(reader, picture);
      }
    }

    if (video.current !== null) {
      start(video.current).catch((error: unknown) => {
        if (!gone()) {
          fail(error);
        }
      });
    }
    return () => {
      left = true;
      window.clearTimeout(timer);
      open?.stop();
    };
  }, []);

  const torch = camera?.torch ?? null;
  return (
    <>
      {torch !== null && (
        <button
          type="button"
          className="cam-button cam-torch"
          aria-label={t.torch}
          aria-pressed={lit}
          onClick={() => {
            // A camera that refuses the light leaves the button as it was.
            torch(!lit)
              .then(() => setLit(!lit))
              .catch(() => undefined);
          }}
        >
          <NavIcon name="torch" />
        </button>
      )}
      <div className="cam-finder">
        {/* A live picture with no sound: there is nothing to caption. */}
        <video ref={video} autoPlay muted playsInline aria-hidden="true" />
        <svg viewBox="0 0 100 100" aria-hidden="true">
          <path d="M3 22V9a6 6 0 0 1 6-6h13M78 3h13a6 6 0 0 1 6 6v13M97 78v13a6 6 0 0 1-6 6H78M22 97H9a6 6 0 0 1-6-6V78" />
        </svg>
      </div>
      <output className="cam-hint">{camera === null ? t.opening : t.aim}</output>
    </>
  );
}
