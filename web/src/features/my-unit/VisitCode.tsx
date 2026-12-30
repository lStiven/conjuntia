import { useState } from "react";
import { StateShape } from "../../components/shapes";
import { saveFile } from "../../components/file-drop/saveFile";
import { canShareImages, drawQr, groupDigits, qrImage } from "./qr";
import { texts } from "./texts";
import type { Visit, VisitCredential } from "./visits";

const t = texts.visitors;
const FILE_NAME = "codigo-de-entrada.png";

/**
 * A working code: the picture (dark on white in every theme, or a scanner misses it), its six
 * digits to type at the gate if the camera fails, and the ways to send it. Whoever has it can get in, so it is shown
 * only when asked for and never stored.
 */
export function VisitCode({ visit, code }: { visit: Visit; code: VisitCredential }) {
  const [failed, setFailed] = useState(false);
  const { size, path } = drawQr(code.token);

  async function send(deliver: (file: File) => Promise<void> | void) {
    setFailed(false);
    try {
      await deliver(await qrImage(code, FILE_NAME));
    } catch (error) {
      // Closing the share sheet rejects too: that is a choice, not a failure.
      setFailed(!(error instanceof DOMException && error.name === "AbortError"));
    }
  }

  return (
    <div className="mu-code">
      <svg
        className="mu-qr"
        viewBox={`0 0 ${String(size)} ${String(size)}`}
        role="img"
        aria-label={t.qrAlt(visit.name)}
        shapeRendering="crispEdges"
      >
        <path d={path} />
      </svg>
      <p className="mu-digits">
        <code>{groupDigits(code.digits)}</code>
        <span className="muted">{t.digits}</span>
      </p>
      <p className="notice warn">
        <StateShape shape="warn" />
        <span>{t.warning}</span>
      </p>
      <div className="mu-actions">
        {canShareImages() && (
          <button
            type="button"
            className="btn main"
            onClick={() => {
              void send((file) =>
                navigator.share({ files: [file], title: t.shareTitle(visit.name) }),
              );
            }}
          >
            {t.share}
          </button>
        )}
        <button
          type="button"
          className="btn"
          onClick={() => {
            void send(saveFile);
          }}
        >
          {t.save}
        </button>
      </div>
      {failed && (
        <p className="notice warn" role="alert">
          <StateShape shape="warn" />
          <span>{t.imageFailed}</span>
        </p>
      )}
    </div>
  );
}
