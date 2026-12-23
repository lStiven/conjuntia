import { useState } from "react";
import { StateShape } from "../../components/shapes";
import { canShareImages, drawQr, qrImage, saveFile } from "./qr";
import { texts } from "./texts";
import type { Visit } from "./visits";

const t = texts.visitors;
const FILE_NAME = "codigo-de-entrada.png";

/**
 * A working code: the picture (dark on white in every theme, or a scanner misses it), the code
 * in letters as a fallback, and the ways to send it. Whoever has it can get in, so it is shown
 * only when asked for and never stored.
 */
export function VisitCode({ visit, token }: { visit: Visit; token: string }) {
  const [failed, setFailed] = useState(false);
  const { size, path } = drawQr(token);

  async function send(deliver: (file: File) => Promise<void> | void) {
    setFailed(false);
    try {
      await deliver(await qrImage(token, FILE_NAME));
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
      <p className="muted">
        {t.code} <code>{token}</code>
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
