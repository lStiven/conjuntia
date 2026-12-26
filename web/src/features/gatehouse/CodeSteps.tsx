import { Link } from "@tanstack/react-router";
import { Fragment, useId, useState, type SubmitEvent } from "react";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { timeOf } from "../my-unit";
import { DOCUMENT, commonWords, type Direction, type Failure, type Receipt } from "./crossing";
import { texts } from "./texts";

/** "Código leído" or, by hand, "Código escrito": the optional document (author, 2026-12-23), before the entry is sent. */
export function DocumentStep({
  title,
  initial,
  rejected,
  onRegister,
  onCancel,
}: {
  title: string;
  /** What was typed before the backend refused it. */
  initial: string;
  rejected: boolean;
  onRegister: (document: string | null) => void;
  onCancel: () => void;
}) {
  const t = texts.code;
  const id = useId();
  const heading = usePageHeading(title);
  const [written, setWritten] = useState(initial);
  const [invalid, setInvalid] = useState(rejected);

  function submit(event: SubmitEvent) {
    event.preventDefault();
    const document = written.trim();
    if (document !== "" && !DOCUMENT.test(document)) {
      setInvalid(true);
      return;
    }
    onRegister(document === "" ? null : document);
  }

  return (
    <form className="door-step" onSubmit={submit} noValidate>
      <header className="units-head">
        <h1 ref={heading} tabIndex={-1}>
          {title}
        </h1>
        <p>{t.lead}</p>
      </header>
      <div className="panel field">
        <label htmlFor={id}>{t.document}</label>
        <input
          id={id}
          value={written}
          autoComplete="off"
          aria-invalid={invalid}
          aria-describedby={invalid ? `${id}-error ${id}-note` : `${id}-note`}
          onChange={(event) => {
            setInvalid(false);
            setWritten(event.target.value);
          }}
        />
        {invalid && (
          <p id={`${id}-error`} className="gate-error" role="alert">
            {t.documentInvalid}
          </p>
        )}
        <span id={`${id}-note`} className="muted">
          {t.documentNote}
        </span>
      </div>
      <div className="door-end">
        <button type="submit" className="btn main door-big">
          {texts.register.in}
        </button>
        <button type="button" className="btn" onClick={onCancel}>
          {texts.register.cancel}
        </button>
      </div>
    </form>
  );
}

const MARKS = {
  ok: ["M32 3a29 29 0 1 0 0 58 29 29 0 0 0 0-58z", "M20 33l9 9 16-18"],
  bad: ["M22 4h20l18 18v20L42 60H22L4 42V22z", "M23 23l18 18M41 23L23 41"],
  warn: ["M32 5L61 58H3z", "M32 25v16M32 49v1"],
} as const;

function Mark({ state }: { state: keyof typeof MARKS }) {
  return (
    <svg className="result-mark" viewBox="0 0 64 64" aria-hidden="true">
      {MARKS[state].map((path) => (
        <path key={path} d={path} />
      ))}
    </svg>
  );
}

/** "Puede entrar": where they go, in letters that are read at a glance. */
export function ReceiptStep({
  receipt,
  gateName,
  onNext,
  onHome,
}: {
  receipt: Receipt;
  gateName: string;
  onNext: () => void;
  onHome: () => void;
}) {
  const t = texts.receipt;
  const verb = t[receipt.direction];
  // The heading takes the focus, so a screen reader says the whole answer at once.
  const heading = usePageHeading(verb);
  return (
    <section className="door-full door-result ok">
      <Mark state="ok" />
      <h1 ref={heading} tabIndex={-1}>
        <span className="result-verb">{verb}</span>
        {texts.unitLines(receipt.tower, receipt.number).map((line) => (
          <Fragment key={line}>
            {" "}
            <span className="result-unit">{line}</span>
          </Fragment>
        ))}
      </h1>
      {receipt.who !== null && <p className="result-who">{receipt.who}</p>}
      <p>{t.when(timeOf(receipt.at), gateName)}</p>
      <div className="door-end">
        <button type="button" className="btn result-main" onClick={onNext}>
          {t.next}
        </button>
        <button type="button" className="btn result-other" onClick={onHome}>
          {texts.back}
        </button>
      </div>
    </section>
  );
}

interface Told {
  readonly state: "bad" | "warn";
  readonly verb: string;
  readonly words: readonly [string, string];
  readonly remedy: "without-code" | "retry" | "sign-in" | "none";
}

function tell(failure: Failure, direction: Direction, afterLoss: boolean): Told {
  const t = texts.refused;
  const refused = { state: "bad", verb: t[direction], remedy: "without-code" } as const;
  switch (failure.kind) {
    case "refused": {
      const [title, text] = t.reasons[failure.reason];
      const repeated = failure.reason === "used" && afterLoss;
      return { ...refused, words: [title, repeated ? t.usedAfterLoss : text] };
    }
    case "not-found":
    case "rejected":
      return { ...refused, words: t.unknown };
    case "session":
    case "forbidden":
      return {
        state: "warn",
        verb: t.unconfirmed,
        words: commonWords(failure.kind),
        remedy: failure.kind === "session" ? "sign-in" : "none",
      };
    case "too-many":
      return {
        state: "warn",
        verb: t.unconfirmed,
        words: commonWords(failure.kind),
        remedy: "without-code",
      };
    // `default` only so the function always returns (consistent-return): no answer came.
    case "offline":
    case "server":
    default:
      return {
        state: "warn",
        verb: t.unconfirmed,
        words: commonWords(failure.kind),
        remedy: "retry",
      };
  }
}

/** "No puede entrar" and "Sin conexión": why, and the one thing that helps. */
export function RefusedStep({
  failure,
  direction,
  afterLoss,
  onRetry,
  onWithoutCode,
  onHome,
}: {
  failure: Failure;
  direction: Direction;
  /** The same code was tried just before and no answer came. */
  afterLoss: boolean;
  onRetry: () => void;
  onWithoutCode: () => void;
  onHome: () => void;
}) {
  const t = texts.refused;
  const { state, verb, words, remedy } = tell(failure, direction, afterLoss);
  const [title, text] = words;
  const heading = usePageHeading(title);
  return (
    <section className={`door-full door-result ${state}`}>
      <Mark state={state} />
      <h1 ref={heading} tabIndex={-1}>
        <span className="result-verb">{verb}.</span> <span className="result-title">{title}</span>
      </h1>
      <p className="result-who">{text}</p>
      <div className="door-end">
        {remedy === "retry" && (
          <button type="button" className="btn result-main" onClick={onRetry}>
            {t.retry}
          </button>
        )}
        {remedy === "without-code" && (
          <button type="button" className="btn result-main" onClick={onWithoutCode}>
            {direction === "in" ? t.askUnit : t.withDocument}
          </button>
        )}
        {remedy === "sign-in" && (
          <Link to="/ingresar" className="btn result-main">
            {texts.signIn}
          </Link>
        )}
        <button type="button" className="btn result-other" onClick={onHome}>
          {texts.back}
        </button>
      </div>
    </section>
  );
}
