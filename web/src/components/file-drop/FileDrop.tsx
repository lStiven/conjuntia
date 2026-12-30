import {
  useEffect,
  useId,
  useRef,
  useState,
  type DragEvent as ReactDragEvent,
  type RefObject,
} from "react";
import { PHONE, useMediaQuery } from "../panel-frame/useMediaQuery";
import "./file-drop.css";
import { readInBrowser, type FileReading } from "./readFile";
import { sizeText, texts } from "./texts";

/** What a drop zone accepts. The backend stays the truth: this only spares a wrong pick. */
export interface FileKind {
  /** How the kind is named in words (".csv"). */
  readonly name: string;
  /** Lower-case extensions with their dot. */
  readonly extensions: readonly string[];
  /** MIME types browsers report for it; an empty type is always let through (Windows reports none). */
  readonly mimeTypes: readonly string[];
}

export interface FileDropProps {
  /** The name of the (hidden) file input, for assistive technology and tests ("Archivo CSV"). */
  readonly label: string;
  readonly kind: FileKind;
  /** The largest file taken, in bytes. */
  readonly maxBytes?: number;
  readonly multiple?: boolean;
  readonly disabled?: boolean;
  /** Ids of the texts that describe the control further (the card's help and problem). */
  readonly describedBy?: string;
  /** Called with the files that are read and ready, whenever that list changes. */
  readonly onFiles: (files: readonly File[]) => void;
  /** Called at once when the person picks or drops something, before it is read. */
  readonly onPick?: () => void;
  /** Changing it empties the zone (after a successful send). */
  readonly resetKey?: number;
  /** The input, so a screen can open the picker from a button of its own. */
  readonly inputRef?: RefObject<HTMLInputElement | null>;
}

type Phase = "reading" | "ready" | "failed";

interface Item {
  readonly id: number;
  readonly file: File;
  readonly phase: Phase;
  readonly loaded: number;
  readonly reason: string | null;
  /** A read that failed can be tried again; a wrong type or size cannot. */
  readonly retryable: boolean;
}

type Over = "ok" | "no" | "many" | null;

function isAllowed(file: File, kind: FileKind): boolean {
  const name = file.name.toLowerCase();
  return kind.extensions.some((extension) => name.endsWith(extension));
}

/** What a file being dragged looks like before it is dropped (only its type is visible then). */
function dragVerdict(event: ReactDragEvent, kind: FileKind, multiple: boolean): Over {
  const files = Array.from(event.dataTransfer.items).filter((item) => item.kind === "file");
  if (!multiple && files.length > 1) {
    return "many";
  }
  const wrong = files.some((item) => item.type !== "" && !kind.mimeTypes.includes(item.type));
  return wrong ? "no" : "ok";
}

function carriesFiles(event: DragEvent): boolean {
  return event.dataTransfer?.types.includes("Files") ?? false;
}

/**
 * The one way to hand a file to the app (design roadmap 2.4): a box that is also a button, with
 * a state for each moment (rest, dragging a valid file, dragging an invalid one, reading, ready,
 * failed). It reads the file in the browser part by part and shows the bytes read, so the bar is
 * real. It does not send anything: the screen keeps the `File` and sends it unchanged. Every
 * change is a transition; with reduced motion only color and opacity change.
 */
export function FileDrop({
  label,
  kind,
  maxBytes,
  multiple = false,
  disabled = false,
  describedBy,
  onFiles,
  onPick,
  resetKey = 0,
  inputRef,
}: FileDropProps) {
  const ownInput = useRef<HTMLInputElement>(null);
  const input = inputRef ?? ownInput;
  // Nothing is dragged on a phone: there the zone is a button that says so.
  const phone = useMediaQuery(PHONE);
  const hintId = useId();
  const [items, setItems] = useState<readonly Item[]>([]);
  const [over, setOver] = useState<Over>(null);
  const [armed, setArmed] = useState(false);
  const readings = useRef<Map<number, FileReading>>(new Map());
  const nextId = useRef(1);
  const reported = useRef("");
  const callbacks = useRef({ onFiles, onPick });
  useEffect(() => {
    callbacks.current = { onFiles, onPick };
  });

  const patch = (id: number, change: Partial<Item>) => {
    setItems((current) => current.map((item) => (item.id === id ? { ...item, ...change } : item)));
  };

  const start = (id: number, file: File) => {
    const reading = readInBrowser(file, (loaded) => {
      patch(id, { loaded });
    });
    readings.current.set(id, reading);
    const settle = async () => {
      try {
        const finished = await reading.done;
        readings.current.delete(id);
        if (finished) {
          patch(id, { phase: "ready", loaded: file.size });
        }
      } catch {
        readings.current.delete(id);
        patch(id, { phase: "failed", reason: texts.readFailed, retryable: true });
      }
    };
    void settle();
  };

  const add = (picked: readonly File[]) => {
    if (picked.length === 0) {
      return;
    }
    callbacks.current.onPick?.();
    const taken = multiple ? picked : picked.slice(0, 1);
    if (!multiple) {
      readings.current.forEach((reading) => {
        reading.cancel();
      });
      readings.current.clear();
    }
    const fresh = taken.map((file): Item => {
      const id = nextId.current++;
      const wrongType = !isAllowed(file, kind);
      const tooLarge = maxBytes !== undefined && file.size > maxBytes;
      if (wrongType || tooLarge) {
        return {
          id,
          file,
          phase: "failed",
          loaded: 0,
          retryable: false,
          reason: wrongType
            ? texts.notThisType(kind.name)
            : texts.tooLarge(sizeText(file.size), sizeText(maxBytes ?? 0)),
        };
      }
      return { id, file, phase: "reading", loaded: 0, reason: null, retryable: false };
    });
    setItems((current) => (multiple ? [...current, ...fresh] : fresh));
    fresh.forEach((item) => {
      if (item.phase === "reading") {
        start(item.id, item.file);
      }
    });
  };

  const drop = (id: number) => {
    readings.current.get(id)?.cancel();
    readings.current.delete(id);
    setItems((current) => current.filter((item) => item.id !== id));
  };

  const retry = (item: Item) => {
    patch(item.id, { phase: "reading", loaded: 0, reason: null, retryable: false });
    start(item.id, item.file);
  };

  // The screen hears about the files that are ready, and only when that list changes.
  useEffect(() => {
    const ready = items.filter((item) => item.phase === "ready");
    const signature = ready.map((item) => String(item.id)).join(",");
    if (signature !== reported.current) {
      reported.current = signature;
      callbacks.current.onFiles(ready.map((item) => item.file));
    }
  }, [items]);

  // A new key (a successful send) empties the zone.
  const firstKey = useRef(resetKey);
  useEffect(() => {
    if (firstKey.current === resetKey) {
      return;
    }
    firstKey.current = resetKey;
    readings.current.forEach((reading) => {
      reading.cancel();
    });
    readings.current.clear();
    setItems([]);
  }, [resetKey, readings]);

  // Leaving the screen stops any read still going.
  useEffect(() => {
    const active = readings.current;
    return () => {
      active.forEach((reading) => {
        reading.cancel();
      });
    };
  }, [readings]);

  // While a file is over the page, the zone says it is the place to drop it.
  useEffect(() => {
    let depth = 0;
    const enter = (event: DragEvent) => {
      if (carriesFiles(event)) {
        depth += 1;
        setArmed(true);
      }
    };
    const leave = (event: DragEvent) => {
      if (carriesFiles(event)) {
        depth = Math.max(0, depth - 1);
        setArmed(depth > 0);
      }
    };
    const end = () => {
      depth = 0;
      setArmed(false);
    };
    document.addEventListener("dragenter", enter);
    document.addEventListener("dragleave", leave);
    document.addEventListener("drop", end);
    document.addEventListener("dragend", end);
    return () => {
      document.removeEventListener("dragenter", enter);
      document.removeEventListener("dragleave", leave);
      document.removeEventListener("drop", end);
      document.removeEventListener("dragend", end);
    };
  }, []);

  const showZone = multiple || items.length === 0;
  const zone =
    over === "ok"
      ? { cls: "ok", icon: "up", msg: texts.over, hint: texts.overHint(kind.name) }
      : over === "no"
        ? {
            cls: "no",
            icon: "alert",
            msg: texts.wrongType(kind.name),
            hint: texts.wrongTypeHint(kind.name),
          }
        : over === "many"
          ? { cls: "no", icon: "alert", msg: texts.onlyOne, hint: texts.onlyOneHint }
          : {
              cls: armed ? "armed" : "",
              icon: "up",
              msg: phone ? texts.choose : texts.rest,
              hint: texts.restHint(kind.name),
            };

  const open = () => {
    if (!disabled) {
      input.current?.click();
    }
  };

  return (
    <div className="filedrop">
      <input
        ref={input}
        type="file"
        className="sr-only"
        tabIndex={-1}
        aria-label={label}
        aria-describedby={describedBy}
        accept={[...kind.extensions, ...kind.mimeTypes].join(",")}
        multiple={multiple}
        disabled={disabled}
        onChange={(event) => {
          add(Array.from(event.target.files ?? []));
          // The same file can be picked again after it was removed.
          event.target.value = "";
        }}
      />
      {showZone && (
        <button
          type="button"
          className={`filedrop-zone${zone.cls === "" ? "" : ` ${zone.cls}`}`}
          disabled={disabled}
          aria-describedby={describedBy === undefined ? hintId : `${hintId} ${describedBy}`}
          onClick={open}
          onDragOver={(event) => {
            event.preventDefault();
            if (!disabled) {
              setOver(dragVerdict(event, kind, multiple));
            }
          }}
          onDragLeave={() => {
            setOver(null);
          }}
          onDrop={(event) => {
            event.preventDefault();
            setOver(null);
            if (!disabled && over !== "many") {
              add(Array.from(event.dataTransfer.files));
            }
          }}
        >
          <span className="filedrop-icon">
            <Icon name={zone.icon} />
          </span>
          <span className="filedrop-msg">{zone.msg}</span>
          <span className="filedrop-hint" id={hintId}>
            {zone.hint}
          </span>
        </button>
      )}
      <ul className="filedrop-files" aria-live="polite">
        {items.map((item) => (
          <FileRow
            key={item.id}
            item={item}
            onCancel={() => {
              drop(item.id);
            }}
            onRetry={() => {
              retry(item);
            }}
            onRemove={() => {
              drop(item.id);
            }}
          />
        ))}
      </ul>
    </div>
  );
}

function percentOf(item: Item): number {
  return item.file.size === 0 ? 100 : Math.floor((item.loaded / item.file.size) * 100);
}

function FileRow({
  item,
  onCancel,
  onRetry,
  onRemove,
}: {
  item: Item;
  onCancel: () => void;
  onRetry: () => void;
  onRemove: () => void;
}) {
  const name = item.file.name;
  const percent = item.phase === "ready" ? 100 : percentOf(item);
  const status =
    item.phase === "reading" ? texts.reading : item.phase === "ready" ? texts.ready : item.reason;
  return (
    <li className={`filedrop-file ${item.phase}`}>
      <span className="filedrop-fic">
        <Icon
          name={item.phase === "ready" ? "check" : item.phase === "failed" ? "alert" : "file"}
        />
      </span>
      <div className="filedrop-meta">
        <strong>{name}</strong>
        <span className="filedrop-status">
          {sizeText(item.file.size)} · {status}
        </span>
        {/* The native element says it to assistive technology; the drawn bar is for the eyes. */}
        <progress
          className="sr-only"
          max={100}
          value={percent}
          aria-label={texts.readingOf(name)}
        />
        <div className="filedrop-bar" aria-hidden="true">
          <i style={{ transform: `scaleX(${String(percent / 100)})` }} />
        </div>
      </div>
      <span className="filedrop-end">
        <span className="filedrop-pct">{texts.percent(percent)}</span>
        {item.phase === "reading" && (
          <button
            type="button"
            className="btn small"
            aria-label={texts.cancelFile(name)}
            onClick={onCancel}
          >
            {texts.cancel}
          </button>
        )}
        {item.phase === "failed" && item.retryable && (
          <button
            type="button"
            className="btn small"
            aria-label={texts.retryFile(name)}
            onClick={onRetry}
          >
            {texts.retry}
          </button>
        )}
        {item.phase !== "reading" && (
          <button
            type="button"
            className="btn small quiet"
            aria-label={texts.removeFile(name)}
            onClick={onRemove}
          >
            {texts.remove}
          </button>
        )}
      </span>
    </li>
  );
}

const PATHS: Record<string, string> = {
  up: "M12 16V4M7 9l5-5 5 5M4 20h16",
  alert: "M8 2h8l6 6v8l-6 6H8l-6-6V8zM12 8v5M12 16.5v.01",
  check: "M20 6L9 17l-5-5",
  file: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6",
};

function Icon({ name }: { name: string }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className="filedrop-svg">
      <path d={PATHS[name] ?? ""} />
    </svg>
  );
}

/** The kind of file the units and account-status screens take. Browsers report a .csv as `text/csv`, as `application/vnd.ms-excel` or as nothing. */
export const CSV_FILE: FileKind = {
  name: ".csv",
  extensions: [".csv"],
  mimeTypes: ["text/csv", "application/vnd.ms-excel"],
};
