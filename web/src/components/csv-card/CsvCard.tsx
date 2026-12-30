import { Link } from "@tanstack/react-router";
import { useId, useRef, useState, type ReactNode } from "react";
import { CSV_FILE, FileDrop } from "../file-drop/FileDrop";
import { saveFile } from "../file-drop/saveFile";
import { LineIcon } from "../line-icon/LineIcon";
import { StateShape } from "../shapes";
import { readCsv, sheetCsv, type CsvReading, type RowProblem } from "./csv";
import "./csv-card.css";
import type { CsvTask, FileProblem } from "./task";
import { texts as t } from "./texts";

/** How many rows are shown of a file, and how many of its errors. */
const SAMPLE = 3;
const ERRORS = 20;

interface Picked {
  readonly name: string;
  /** Its bytes when it was read: what is sent is what was shown, even if the file changes. */
  readonly content: ArrayBuffer;
  readonly reading: CsvReading;
}

/** Each step replaces the one before, so its title takes the focus and is read aloud. */
const focusTitle = (title: HTMLHeadingElement | null) => {
  title?.focus();
};

/** The file to send: the one picked, or the same rows as the backend reads them. */
function toSend({ name, content, reading }: Picked): File {
  return new File([reading.rewritten ?? content], name, { type: "text/csv" });
}

/**
 * The card that does something with one CSV (mockup "MC · 15", approved by the author 2026-12-30):
 * what to do, the file, what it says, and what happened, one step at a time. Nothing is sent
 * before the person has seen what the file would do. The screen says what each task reads, sends
 * and answers (`CsvTask`).
 */
export function CsvCard({
  id,
  title,
  tasks,
}: {
  id: string;
  title: string;
  tasks: readonly [CsvTask, ...CsvTask[]];
}) {
  const [chosen, setChosen] = useState(tasks[0].id);
  const task = tasks.find((one) => one.id === chosen) ?? tasks[0];
  const [picked, setPicked] = useState<Picked | null>(null);
  // Bumped to empty the zone: another task, or another file after an answer.
  const [emptied, setEmptied] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const latest = useRef<File | null>(null);
  const openPicker = () => {
    if (!task.pending) {
      input.current?.click();
    }
  };

  const read = async (file: File) => {
    latest.current = file;
    const content = await file.arrayBuffer();
    // Another file, or another task, may have been chosen while this one was read.
    if (latest.current === file) {
      setPicked({ name: file.name, content, reading: readCsv(content, task.columns) });
    }
  };
  const forget = () => {
    latest.current = null;
    setPicked(null);
    task.reset();
  };
  const startOver = () => {
    forget();
    setEmptied(emptied + 1);
  };

  return (
    <section className="panel csv-card" aria-labelledby={id}>
      <div className="panel-head">
        <h2 id={id} ref={heading} tabIndex={-1}>
          {title}
        </h2>
      </div>
      {tasks.length > 1 && (
        <TaskChoice
          tasks={tasks}
          chosen={task.id}
          disabled={task.pending}
          onChoose={(next) => {
            startOver();
            setChosen(next);
          }}
        />
      )}
      {picked === null && <Instructions key={task.id} task={task} helpId={`${id}-help`} />}
      {/* It stays in the page so "Cambiar" can open the picker; its own row gives way to ours. */}
      <div hidden={picked !== null}>
        <FileDrop
          label={t.file}
          kind={CSV_FILE}
          inputRef={input}
          resetKey={emptied}
          disabled={task.pending}
          describedBy={`${id}-help`}
          onPick={forget}
          onFiles={([file]) => {
            if (file !== undefined) {
              void read(file);
            }
          }}
        />
      </div>
      {picked !== null && (
        <Outcome
          task={task}
          picked={picked}
          onChange={openPicker}
          onStartOver={() => {
            startOver();
            heading.current?.focus(); // the button pressed is gone
          }}
        />
      )}
    </section>
  );
}

function TaskChoice({
  tasks,
  chosen,
  disabled,
  onChoose,
}: {
  tasks: readonly CsvTask[];
  chosen: string;
  disabled: boolean;
  onChoose: (id: string) => void;
}) {
  const name = useId();
  return (
    <fieldset className="csv-choice" disabled={disabled}>
      <legend className="sr-only">{t.choose}</legend>
      {tasks.map(({ id, label }) => (
        <label key={id}>
          <input
            type="radio"
            name={name}
            checked={id === chosen}
            onChange={() => {
              onChoose(id);
            }}
          />
          <span>{label}</span>
        </label>
      ))}
    </fieldset>
  );
}

function Instructions({ task, helpId }: { task: CsvTask; helpId: string }) {
  const { template, columns } = task;
  return (
    <>
      <div className="csv-help">
        <p className="muted" id={helpId}>
          {task.help}
        </p>
        <button
          type="button"
          className="csv-link"
          onClick={() => {
            saveFile(
              new File([sheetCsv(columns, template.rows)], template.fileName, { type: "text/csv" }),
            );
          }}
        >
          <LineIcon d="M12 5v11M7.5 11.5L12 16l4.5-4.5M5 20h14" />
          {template.label}
        </button>
      </div>
      <details className="csv-columns">
        <summary>
          {t.columns}
          <LineIcon d="M7 10l5 5 5-5" />
        </summary>
        <dl>
          {columns.map(({ key, name, what }) => (
            <div key={key}>
              <dt>{name}</dt>
              <dd>{what}</dd>
            </div>
          ))}
        </dl>
      </details>
    </>
  );
}

/** What the picked file says, what is wrong with it, or what became of it once sent. */
function Outcome({
  task,
  picked,
  onChange,
  onStartOver,
}: {
  task: CsvTask;
  picked: Picked;
  onChange: () => void;
  onStartOver: () => void;
}) {
  const { reading } = picked;
  if (task.done !== null) {
    const { title, detail } = task.done(reading.rows);
    return (
      <>
        <Verdict shape="ok" title={title}>
          <p className="muted">{detail}</p>
        </Verdict>
        <button type="button" className="btn csv-act" onClick={onStartOver}>
          {t.another}
        </button>
      </>
    );
  }
  const fileRow = <FileLine name={picked.name} disabled={task.pending} onChange={onChange} />;
  if (reading.unreadable !== null) {
    const why = t.unreadable[reading.unreadable];
    const keys = task.columns.map(({ key }) => key).join(", ");
    return (
      <>
        {fileRow}
        <Refused title={typeof why === "string" ? why : why(keys)} onChange={onChange} />
      </>
    );
  }
  const review = task.review(reading.rows);
  const problems = [...reading.problems, ...review.problems].toSorted((a, b) => a.line - b.line);
  if (problems.length > 0) {
    return (
      <>
        {fileRow}
        <Refused title={`${t.badRows(problems.length)} ${task.nothingDone}`} onChange={onChange}>
          <RowList rows={problems.slice(0, ERRORS)} />
          {problems.length > ERRORS && <p className="muted">{t.more(problems.length - ERRORS)}</p>}
        </Refused>
      </>
    );
  }
  if (task.problem !== null && task.problem.rows.length > 0) {
    return (
      <>
        {fileRow}
        <Refused title={task.problem.message} onChange={onChange}>
          <RowList rows={task.problem.rows} technical />
          {task.problem.truncated && <p className="muted">{t.truncated}</p>}
        </Refused>
      </>
    );
  }
  const more = review.rows.length - SAMPLE;
  return (
    <>
      {fileRow}
      <div className="csv-found">
        <h3 ref={focusTitle} tabIndex={-1}>
          {review.title}
        </h3>
        {review.rows.length > 0 && (
          <ul className="csv-rows">
            {review.rows.slice(0, SAMPLE).map(({ line, name, detail }) => (
              <li key={line}>
                <strong>{name}</strong>
                <span className="muted">{detail}</span>
              </li>
            ))}
          </ul>
        )}
        {(more > 0 || review.note !== null) && (
          <p className="muted">
            {more > 0 && t.more(more)} {review.note}
          </p>
        )}
      </div>
      {review.warning !== null && (
        <p className="csv-warning">
          <StateShape shape="warn" />
          <span>{review.warning}</span>
        </p>
      )}
      {task.problem !== null && <Unsent problem={task.problem} />}
      {review.action !== null && task.problem?.signInInstead !== true && (
        <button
          type="button"
          className="btn main csv-act"
          // aria-disabled, not disabled: the focus stays on the button while it is sent.
          aria-disabled={task.pending}
          onClick={() => {
            if (!task.pending) {
              task.send(toSend(picked));
            }
          }}
        >
          {task.pending ? t.sending : review.action}
        </button>
      )}
    </>
  );
}

function FileLine({
  name,
  disabled,
  onChange,
}: {
  name: string;
  disabled: boolean;
  onChange: () => void;
}) {
  return (
    <div className="csv-file">
      <LineIcon d="M6 3h8l4 4v14H6zM14 3v4h4" />
      <span>{name}</span>
      <button
        type="button"
        className="csv-link"
        aria-label={t.changeFile(name)}
        aria-disabled={disabled}
        onClick={onChange}
      >
        {t.change}
      </button>
    </div>
  );
}

/** A state told by its shape and its title, with what explains it under it. */
function Verdict({
  shape,
  title,
  children,
}: {
  shape: "ok" | "bad";
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className={`csv-verdict ${shape}`}>
      <StateShape shape={shape} />
      <div>
        <h3 ref={focusTitle} tabIndex={-1}>
          {title}
        </h3>
        {children}
      </div>
    </div>
  );
}

function Refused({
  title,
  onChange,
  children,
}: {
  title: string;
  onChange: () => void;
  children?: ReactNode;
}) {
  return (
    <>
      <Verdict shape="bad" title={title}>
        {children}
      </Verdict>
      <button type="button" className="btn main csv-act" onClick={onChange}>
        {t.corrected}
      </button>
    </>
  );
}

/** Rows by their number; the backend's English text is marked as a technical detail. */
function RowList({
  rows,
  technical = false,
}: {
  rows: readonly RowProblem[];
  technical?: boolean;
}) {
  return (
    <ul className="csv-rows">
      {rows.map(({ line, message }) => (
        <li key={`${String(line)}-${message}`}>
          <span>
            <strong>{t.row(line)}</strong>{" "}
            <span className="muted">
              {technical ? (
                <>
                  {t.detail}, <span lang="en">{message}</span>
                </>
              ) : (
                message
              )}
            </span>
          </span>
        </li>
      ))}
    </ul>
  );
}

/** The file is fine but it was not applied: the button stays, to try again. */
function Unsent({ problem }: { problem: FileProblem }) {
  return (
    <div className="notice bad">
      <StateShape shape="bad" />
      <div>
        <p role="alert">{problem.message}</p>
        {problem.signInInstead && (
          <Link to="/ingresar" className="btn main">
            {t.signIn}
          </Link>
        )}
      </div>
    </div>
  );
}
