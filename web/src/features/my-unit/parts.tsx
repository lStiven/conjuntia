import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { StateShape, type Shape } from "../../components/shapes";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { describeProblem, sessionEnded, type Action } from "./problem";
import { texts } from "./texts";

/** A state said in words and by its shape. */
export function StatePill({ shape, children }: { shape: Shape; children: ReactNode }) {
  return (
    <span className={`mu-pill ${shape}`}>
      <StateShape shape={shape} />
      {children}
    </span>
  );
}

/** What went wrong, in Spanish, with the way forward: sign in, or try again. */
export function Problem({
  error,
  action,
  onRetry,
}: {
  error: unknown;
  action: Action;
  onRetry?: () => void;
}) {
  return (
    <div className="mu-problem">
      <p className="notice warn" role="alert">
        <StateShape shape="warn" />
        <span>
          {describeProblem(error, action)}{" "}
          {sessionEnded(error) && <Link to="/ingresar">{texts.frame.signIn}</Link>}
        </span>
      </p>
      {onRetry !== undefined && !sessionEnded(error) && (
        <button type="button" className="btn" onClick={onRetry}>
          {texts.frame.retry}
        </button>
      )}
    </div>
  );
}

export function Done({ children }: { children: ReactNode }) {
  return (
    <output className="notice ok">
      <StateShape shape="ok" />
      <span>{children}</span>
    </output>
  );
}

export function Card({
  id,
  title,
  aside,
  children,
}: {
  id: string;
  title: string;
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="panel" aria-labelledby={id}>
      <div className="panel-head">
        <h2 id={id}>{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

/** Rows loading: as tall as the real ones, two lines each. */
export function RowsSkeleton({ label, rows = 2 }: { label: string; rows?: number }) {
  return (
    <SkeletonStatus label={label}>
      <ul className="mu-rows" aria-hidden="true">
        {Array.from({ length: rows }, (_, index) => (
          <li key={index}>
            <span className="mu-two">
              <Skeleton className="skeleton-line" width="55%" />
              <Skeleton className="skeleton-line" width="38%" />
            </span>
          </li>
        ))}
      </ul>
    </SkeletonStatus>
  );
}

interface Query<T> {
  readonly data: T | undefined;
  readonly error: unknown;
  readonly refetch: () => Promise<unknown>;
}

/** One request's three faces: loading, refused, or its data. */
export function Loaded<T>({
  query,
  label,
  rows,
  card,
  children,
}: {
  query: Query<T>;
  label: string;
  rows?: number;
  /** The title of the card the data brings, when these rows are not inside one already. */
  card?: ReactNode;
  children: (data: T) => ReactNode;
}) {
  if (query.data !== undefined) {
    return children(query.data);
  }
  if (query.error !== null) {
    return (
      <Problem
        error={query.error}
        action="load"
        onRetry={() => {
          void query.refetch();
        }}
      />
    );
  }
  const loading = <RowsSkeleton label={label} {...(rows === undefined ? {} : { rows })} />;
  return card === undefined ? (
    loading
  ) : (
    <section className="panel">
      <div className="panel-head">
        <h2>{card}</h2>
      </div>
      {loading}
    </section>
  );
}

/** One choice of a few, as a row of native radios. */
export function Choice<T extends string>({
  legend,
  name,
  options,
  value,
  onChange,
  className = "mu-seg",
  disabled = false,
}: {
  legend: string;
  name: string;
  options: readonly { readonly value: T; readonly label: ReactNode }[];
  value: T;
  onChange: (value: T) => void;
  className?: string;
  disabled?: boolean;
}) {
  return (
    <fieldset className={className} disabled={disabled}>
      <legend>{legend}</legend>
      <div>
        {options.map((option) => (
          <label key={option.value}>
            <input
              type="radio"
              className="sr-only"
              name={name}
              value={option.value}
              checked={option.value === value}
              onChange={() => {
                onChange(option.value);
              }}
            />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** Asks before what cannot be undone, in place of the button that started it. */
export function Confirm({
  question,
  yes,
  no,
  busy,
  onYes,
  onNo,
}: {
  question: string;
  yes: string;
  no: string;
  busy: boolean;
  onYes: () => void;
  onNo: () => void;
}) {
  return (
    <fieldset className="mu-confirm">
      <legend className="sr-only">{question}</legend>
      <p aria-hidden="true">{question}</p>
      <div className="mu-actions">
        <button type="button" className="btn small mu-danger" disabled={busy} onClick={onYes}>
          {yes}
        </button>
        <button type="button" className="btn small" disabled={busy} onClick={onNo}>
          {no}
        </button>
      </div>
    </fieldset>
  );
}
