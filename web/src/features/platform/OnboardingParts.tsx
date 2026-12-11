import { Link } from "@tanstack/react-router";
import { StateShape } from "../../components/shapes";
import type { OnboardingProblem } from "./onboardingProblem";
import { texts } from "./texts";

/**
 * The two steps of creating a community. A finished step carries the ok circle, the current one
 * a filled square, the next one a hollow square; the words say the same for screen readers.
 */
export function OnboardingSteps({ current }: { readonly current: 1 | 2 }) {
  const s = texts.steps;
  return (
    <ol className="onboard-steps" aria-label={s.label}>
      <li
        className={current === 1 ? "on" : "done"}
        aria-current={current === 1 ? "step" : undefined}
      >
        {current === 1 ? <StepMark kind="current" /> : <StateShape shape="ok" />}
        {s.community}
        <span className="sr-only"> {current === 1 ? s.current : s.done}</span>
      </li>
      <li className={current === 2 ? "on" : ""} aria-current={current === 2 ? "step" : undefined}>
        <StepMark kind={current === 2 ? "current" : "next"} />
        {s.administrator}
        {current === 2 && <span className="sr-only"> {s.current}</span>}
      </li>
    </ol>
  );
}

function StepMark({ kind }: { readonly kind: "current" | "next" }) {
  return (
    <svg viewBox="0 0 14 14" aria-hidden="true" className={`step-mark ${kind}`}>
      {kind === "current" ? (
        <rect x="1" y="1" width="12" height="12" />
      ) : (
        <rect x="1.75" y="1.75" width="10.5" height="10.5" />
      )}
    </svg>
  );
}

/** A refused step, in Spanish; a 401 also offers to sign in again. */
export function ProblemNotice({ problem }: { readonly problem: OnboardingProblem }) {
  return (
    <>
      <p className="notice bad" role="alert">
        <StateShape shape="bad" />
        <span>{problem.message}</span>
      </p>
      {problem.signIn && (
        <Link to="/ingresar" className="btn main">
          {texts.shell.signIn}
        </Link>
      )}
    </>
  );
}
