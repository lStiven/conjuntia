import { Link } from "@tanstack/react-router";
import { useId, type ReactNode, type Ref } from "react";
import { NavIcon } from "../../components/panel-nav/NavIcon";
import { StateShape, type Shape } from "../../components/shapes";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import type { Problem } from "./problem";
import { texts } from "./texts";

export function GateGlyph({ icon = "in" }: { icon?: "in" | "out" | "box" }) {
  return (
    <span className={`gate-glyph ${icon}`} aria-hidden="true">
      <NavIcon name={icon} />
    </span>
  );
}

/** Rows loading, in the real rows' own classes: movements end in an hour; packages, in a button. */
export function RowsSkeleton({
  label,
  rows = 3,
  of = "movements",
}: {
  label: string;
  rows?: number;
  of?: "movements" | "packages";
}) {
  const moves = of === "movements";
  return (
    <SkeletonStatus label={label}>
      <ul className={`gate-rows ${moves ? "movement-rows" : "package-rows"}`} aria-hidden="true">
        {Array.from({ length: rows }, (_, row) => (
          <li key={row}>
            {moves && <Skeleton width="40px" height="40px" className="gate-glyph" />}
            <div>
              <Skeleton className="skeleton-line" width="min(9rem, 70%)" />
              <Skeleton className="skeleton-line" width="min(14rem, 90%)" />
            </div>
            {moves ? (
              <Skeleton className="skeleton-line" width="64px" />
            ) : (
              <Skeleton width="108px" height="48px" />
            )}
          </li>
        ))}
      </ul>
    </SkeletonStatus>
  );
}

/** Something the person must read; `alert` when it appears because of what they just did. */
export function Notice({
  shape,
  alert = false,
  children,
}: {
  shape: Shape;
  alert?: boolean;
  children: ReactNode;
}) {
  return (
    <p className={`notice ${shape}`} role={alert ? "alert" : undefined}>
      <StateShape shape={shape} />
      <span>{children}</span>
    </p>
  );
}

/** What was just done. It can take the focus, because the button that did it may be gone. */
export function Done({ ref, children }: { ref: Ref<HTMLOutputElement>; children: ReactNode }) {
  return (
    <output className="notice ok" tabIndex={-1} ref={ref}>
      <StateShape shape="ok" />
      <span>{children}</span>
    </output>
  );
}

export function ProblemNotice({ problem }: { problem: Problem }) {
  return (
    <Notice shape="warn" alert>
      {problem.message} {problem.remedy === "sign-in" && <Link to="/ingresar">{texts.signIn}</Link>}
    </Notice>
  );
}

export function LoadFailure({ problem, onRetry }: { problem: Problem; onRetry: () => void }) {
  return (
    <div className="gate-problem">
      <ProblemNotice problem={problem} />
      {problem.remedy === "retry" && (
        <button type="button" className="btn" onClick={onRetry}>
          {texts.retry}
        </button>
      )}
    </div>
  );
}

/**
 * One text or another in the same place, as large as the longest: a choice that changes the words
 * of a card never changes its shape. Only the text in use is seen and read aloud.
 */
export function Swap({ texts: options, at }: { texts: readonly string[]; at: number }) {
  return (
    <span className="swap">
      {options.map((text, index) => (
        <span key={text} aria-hidden={index !== at}>
          {text}
        </span>
      ))}
    </span>
  );
}

/** One of a few, as native radios: side by side in one bar or, with `chips`, each on its own. */
export function Segments<T extends string>({
  legend,
  options,
  value,
  onChange,
  chips = false,
}: {
  legend: string;
  options: readonly (readonly [T, string])[];
  value: T;
  onChange: (value: T) => void;
  chips?: boolean;
}) {
  const name = useId();
  return (
    <fieldset className={chips ? "gate-chips" : "door-direction"}>
      <legend className="sr-only">{legend}</legend>
      {options.map(([option, label]) => (
        <label key={option}>
          <input
            type="radio"
            name={name}
            checked={option === value}
            onChange={() => onChange(option)}
          />
          <span>{label}</span>
        </label>
      ))}
    </fieldset>
  );
}
