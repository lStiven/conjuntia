import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { StateShape } from "../../components/shapes";
import { Skeleton } from "../../components/skeleton/Skeleton";
import { barWidth, withComma } from "../communities";
import type { Matter } from "./matters";
import { texts } from "./texts";
import type { Check, Topic } from "./useSummary";

/** What the person may do about a matter: the screens they reach, and whether they may change. */
export interface Reach {
  readonly communityId: string;
  /** Residents and units need `units.manage`; roles need `community.configure`. */
  readonly manages: boolean;
  readonly readOnly: boolean;
}

/** One row of the raised card: a figure, what it means and one way forward. */
export function TodoRow({
  figure,
  title,
  children,
  action,
  tone = "",
}: {
  figure: ReactNode;
  title: string;
  children: ReactNode;
  action?: ReactNode;
  tone?: "" | "failed" | "waiting";
}) {
  return (
    <li className={`todo-row ${tone}`.trim()}>
      <div className="todo-figure">{figure}</div>
      <div>
        <h2>{title}</h2>
        {children}
      </div>
      {action}
    </li>
  );
}

function MatterRow({ matter, reach }: { matter: Matter; reach: Reach }) {
  const { communityId, manages, readOnly } = reach;
  const toUnits = (
    <Link to="/c/$communityId/unidades" params={{ communityId }} className="btn main">
      {readOnly ? texts.see.units : texts.coefficients.action}
    </Link>
  );
  switch (matter.kind) {
    case "unreadable":
      return (
        <TodoRow
          figure={<StateShape shape="warn" />}
          title={texts.coefficients.unreadable}
          action={toUnits}
        >
          <p className="muted">{texts.coefficients.unreadableText}</p>
        </TodoRow>
      );
    case "coefficients":
      return (
        <TodoRow
          figure={
            <span className="long">
              {withComma(matter.total)}
              <small> %</small>
            </span>
          }
          title={texts.coefficients.title}
          action={toUnits}
        >
          <p className="muted">
            {texts.coefficients.gap(matter.gap, matter.below)}
            {matter.tolerance === null
              ? texts.coefficients.unjudged
              : texts.coefficients.blocked(matter.tolerance)}
          </p>
          <div className="todo-meter" aria-hidden="true">
            <i style={{ width: barWidth(matter.total) }} />
          </div>
        </TodoRow>
      );
    case "accounts":
      return (
        <TodoRow
          figure={texts.facts.count(matter.without)}
          title={texts.accounts.title(matter.without)}
          action={
            manages && (
              <Link to="/c/$communityId/residentes" params={{ communityId }} className="btn">
                {texts.see.people}
              </Link>
            )
          }
        >
          <p className="muted">{texts.accounts.text(matter.without, matter.adults)}</p>
        </TodoRow>
      );
    case "roles":
    default:
      return (
        <TodoRow
          figure={texts.facts.count(matter.ending.length)}
          title={texts.roles.title(matter.ending.length)}
          action={
            <Link to="/c/$communityId/roles" params={{ communityId }} className="btn">
              {texts.see.roles}
            </Link>
          }
        >
          <p className="muted">{texts.roles.text(matter.ending)}</p>
        </TodoRow>
      );
  }
}

/** The one raised card: what waits on the administration, one action per row. */
export function MattersCard({
  checks,
  reach,
  onRetry,
}: {
  checks: readonly Check[];
  reach: Reach;
  /** The row of a failed check goes away while it is read again: the focus needs a new place. */
  onRetry: () => void;
}) {
  return (
    <ul className="summary-focus">
      {checks.map((check) => {
        if (check.state === "ready" && check.matter !== null) {
          return <MatterRow key={check.topic} matter={check.matter} reach={reach} />;
        }
        if (check.state === "failed") {
          return (
            <TodoRow
              key={check.topic}
              tone="failed"
              figure={<StateShape shape="bad" />}
              title={texts.failed[check.topic].title}
              action={
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    onRetry();
                    check.retry();
                  }}
                >
                  {texts.retry}
                </button>
              }
            >
              <p className="muted">{texts.failed[check.topic].text}</p>
            </TodoRow>
          );
        }
        return null;
      })}
    </ul>
  );
}

/** Nothing to solve: what was looked at, so the calm is a result and not an empty screen. */
export function CalmCard({ topics, tolerated }: { topics: readonly Topic[]; tolerated: boolean }) {
  const line: Record<Topic, string> = {
    coefficients: tolerated ? texts.coefficients.calmTolerated : texts.coefficients.calmExact,
    accounts: texts.accounts.calm,
    roles: texts.roles.calm,
  };
  return (
    <ul className="summary-focus calm">
      {topics.map((topic) => (
        <li key={topic}>
          <StateShape shape="ok" />
          <span>{line[topic]}</span>
        </li>
      ))}
    </ul>
  );
}

/** The raised card loading: three rows with the real rows' own classes (design roadmap 2.6). */
export function MattersSkeleton() {
  return (
    <ul className="summary-focus" aria-hidden="true">
      {[1, 2, 3].map((row) => (
        <li key={row} className="todo-row">
          <div className="todo-figure">
            <Skeleton className="skeleton-line" width="72px" />
          </div>
          <div>
            <Skeleton className="skeleton-line" width="min(15rem, 80%)" />
            <Skeleton className="skeleton-line" width="min(26rem, 100%)" />
          </div>
          <Skeleton width="128px" height="44px" />
        </li>
      ))}
    </ul>
  );
}
