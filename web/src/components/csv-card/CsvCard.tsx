import { Link } from "@tanstack/react-router";
import { useRef, useState, type ReactNode } from "react";
import type { RowErrorResponse } from "../../api/generated/model";
import { CSV_FILE, FileDrop } from "../file-drop/FileDrop";
import { StateShape } from "../shapes";
import "./csv-card.css";
import { texts as t } from "./texts";

export interface FileProblem {
  readonly message: string;
  /** The rows the backend refused, when the whole file was rejected. */
  readonly rows: readonly RowErrorResponse[];
  readonly truncated: boolean;
  /** The session is over: the way forward is to sign in, not to retry. */
  readonly signInInstead: boolean;
}

/** Rows of a file by line; the backend's English text is marked as a technical detail. */
export function FileRows({
  rows,
}: {
  rows: readonly { readonly line: number; readonly unit?: string; readonly detail: string }[];
}) {
  return (
    <ul className="row-errors">
      {rows.map((row) => (
        <li key={`${String(row.line)}-${row.detail}`}>
          <strong>{t.row(row.line)}</strong>
          {row.unit !== undefined && `: ${row.unit}`}{" "}
          <span className="muted">
            ({t.detail}: <span lang="en">{row.detail}</span>)
          </span>
        </li>
      ))}
    </ul>
  );
}

/**
 * The card that sends one CSV: its file, its button, and what the backend answered. It keeps the
 * picked file and lets it go once it is applied; the screen sends it and words the answer.
 */
export function CsvCard({
  id,
  title,
  help,
  submit,
  pending,
  problem,
  done,
  onPick,
  onSend,
  result,
}: {
  id: string;
  title: string;
  help: string;
  submit: string;
  pending: boolean;
  problem: FileProblem | null;
  /** The file was applied: it is let go, so sending it again takes picking a file again. */
  done: boolean;
  onPick: () => void;
  onSend: (file: File) => void;
  result: ReactNode;
}) {
  const input = useRef<HTMLButtonElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [missingFile, setMissingFile] = useState(false);
  const hasProblem = problem !== null || missingFile;
  // Bumped when the file is applied, so the input empties too.
  const [inputKey, setInputKey] = useState(0);
  const [wasDone, setWasDone] = useState(false);
  if (done !== wasDone) {
    setWasDone(done);
    if (done) {
      setFile(null);
      setInputKey(inputKey + 1);
    }
  }

  return (
    <section className="panel" aria-labelledby={id}>
      <div className="panel-head">
        <h2 id={id}>{title}</h2>
      </div>
      <p className="muted" id={`${id}-help`}>
        {help}
      </p>
      <form
        className="upload"
        onSubmit={(event) => {
          event.preventDefault();
          if (pending) {
            return; // aria-disabled, not disabled: focus stays on the button
          }
          if (file === null) {
            setMissingFile(true);
            input.current?.focus();
            return;
          }
          onSend(file);
        }}
      >
        <div className="field">
          {t.file}
          <FileDrop
            label={t.file}
            kind={CSV_FILE}
            zoneRef={input}
            resetKey={inputKey}
            disabled={pending}
            describedBy={hasProblem ? `${id}-help ${id}-problem` : `${id}-help`}
            onPick={onPick}
            onFiles={(files) => {
              setFile(files[0] ?? null);
              setMissingFile(false);
            }}
          />
        </div>
        <button type="submit" className="btn main" aria-disabled={pending}>
          {pending ? t.sending : submit}
        </button>
      </form>
      {hasProblem && (
        <div className="notice bad" id={`${id}-problem`}>
          <StateShape shape="bad" />
          <div>
            <p role="alert">{problem === null ? t.noFile : problem.message}</p>
            {problem !== null && problem.rows.length > 0 && (
              <>
                <p>{t.rejectedList}</p>
                <FileRows
                  rows={problem.rows.map((row) => ({ line: row.line, detail: row.message }))}
                />
                {problem.truncated && <p>{t.truncated}</p>}
              </>
            )}
            {problem?.signInInstead === true && (
              <Link to="/ingresar" className="btn main">
                {t.signIn}
              </Link>
            )}
          </div>
        </div>
      )}
      <div aria-live="polite">{result}</div>
    </section>
  );
}
