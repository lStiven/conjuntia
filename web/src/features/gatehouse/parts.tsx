import { Link } from "@tanstack/react-router";
import { useId, type ReactNode, type Ref } from "react";
import { NavIcon } from "../../components/panel-nav/NavIcon";
import { StateShape, type Shape } from "../../components/shapes";
import type { Problem } from "./problem";
import { texts } from "./texts";

export function GateGlyph({ icon = "in" }: { icon?: "in" | "out" | "box" }) {
  return (
    <span className={`gate-glyph ${icon}`} aria-hidden="true">
      <NavIcon name={icon} />
    </span>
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
