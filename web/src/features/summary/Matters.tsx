import { Link } from "@tanstack/react-router";
import { useId, useState, type CSSProperties, type ReactNode } from "react";
import { Deck } from "../../components/deck/Deck";
import { PHONE, useMediaQuery } from "../../components/panel-frame/useMediaQuery";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonLines } from "../../components/skeleton/Skeleton";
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

interface TodoProps {
  readonly figure: ReactNode;
  readonly title: string;
  readonly children: ReactNode;
  readonly action?: ReactNode;
}

/** One step of the setup card: a figure, what it means and one way forward. */
export function TodoRow({
  figure,
  title,
  children,
  action,
  waiting = false,
}: TodoProps & { readonly waiting?: boolean }) {
  return (
    <li className={waiting ? "todo-row waiting" : "todo-row"}>
      <div className="todo-figure">{figure}</div>
      <div>
        <h2>{title}</h2>
        {children}
      </div>
      {action}
    </li>
  );
}

interface Disclosure {
  readonly open: boolean;
  /** Absent on a phone: there every card is open and one swipe from the next. */
  readonly onToggle?: (() => void) | undefined;
}

/**
 * One matter as a card (visual identity, round 4): the figure and what it means; opening it
 * grows the card and shows the detail and the way forward. The whole head is the button's target.
 */
function MatterCard({ figure, title, children, action, open, onToggle }: TodoProps & Disclosure) {
  const detail = useId();
  return (
    <li className={open ? "matter open" : "matter"} data-slide={title}>
      <div className="matter-head">
        <div className="todo-figure">{figure}</div>
        <h2>
          {onToggle === undefined ? (
            title
          ) : (
            <button type="button" aria-expanded={open} aria-controls={detail} onClick={onToggle}>
              {title}
            </button>
          )}
        </h2>
        {onToggle !== undefined && (
          <svg className="plus" viewBox="0 0 20 20" aria-hidden="true">
            <path d="M3 10h14M10 3v14" />
          </svg>
        )}
      </div>
      <div id={detail} className="matter-more">
        <div>
          <div className="matter-detail">
            {children}
            {action}
          </div>
        </div>
      </div>
    </li>
  );
}

function MatterOf({ matter, reach, ...disclosure }: { matter: Matter; reach: Reach } & Disclosure) {
  const { communityId, manages, readOnly } = reach;
  const toUnits = (
    <Link to="/c/$communityId/unidades" params={{ communityId }} className="btn main">
      {readOnly ? texts.see.units : texts.coefficients.action}
    </Link>
  );
  switch (matter.kind) {
    case "unreadable":
      return (
        <MatterCard
          {...disclosure}
          figure={<StateShape shape="warn" />}
          title={texts.coefficients.unreadable}
          action={toUnits}
        >
          <p className="muted">{texts.coefficients.unreadableText}</p>
        </MatterCard>
      );
    case "coefficients":
      return (
        <MatterCard
          {...disclosure}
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
        </MatterCard>
      );
    case "accounts":
      return (
        <MatterCard
          {...disclosure}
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
        </MatterCard>
      );
    case "roles":
    default:
      return (
        <MatterCard
          {...disclosure}
          figure={texts.facts.count(matter.ending.length)}
          title={texts.roles.title(matter.ending.length)}
          action={
            <Link to="/c/$communityId/roles" params={{ communityId }} className="btn">
              {texts.see.roles}
            </Link>
          }
        >
          <p className="muted">{texts.roles.text(matter.ending)}</p>
        </MatterCard>
      );
  }
}

/** The row of cards. `shares` is what they add up to, an open card counting 2.1 (summary.css). */
function MattersRow({
  shares,
  gaps,
  children,
  hidden = false,
}: {
  shares: number;
  gaps: number;
  children: ReactNode;
  hidden?: boolean;
}) {
  const size = { "--shares": shares, "--gaps": gaps } as CSSProperties;
  return (
    <Deck label={texts.matters} by="peek" waiting={hidden}>
      <div className="matters-box deck-group" aria-hidden={hidden || undefined}>
        <ul className="matters deck-group" style={size}>
          {children}
        </ul>
      </div>
    </Deck>
  );
}

/**
 * What waits on the administration, one card per matter and one of them open: the first until the
 * person chooses. What could not be read is a card that is always open, with its way to retry.
 */
export function MattersCard({
  checks,
  reach,
  onRetry,
}: {
  checks: readonly Check[];
  reach: Reach;
  /** The card of a failed check goes away while it is read again: the focus needs a new place. */
  onRetry: () => void;
}) {
  const first = checks.find((check) => check.state === "ready" && check.matter !== null)?.topic;
  const [chosen, setChosen] = useState<Topic | null>();
  const open = chosen === undefined ? first : chosen;
  const phone = useMediaQuery(PHONE);
  const failed = checks.filter((check) => check.state === "failed").length;
  const ready = checks.filter((check) => check.state === "ready" && check.matter !== null).length;
  return (
    <MattersRow
      shares={ready + 2.1 * failed + (ready > 0 ? 1.1 : 0)}
      gaps={Math.max(ready + failed - 1, 0)}
    >
      {checks.map((check) => {
        if (check.state === "ready" && check.matter !== null) {
          return (
            <MatterOf
              key={check.topic}
              matter={check.matter}
              reach={reach}
              open={phone || open === check.topic}
              onToggle={
                phone ? undefined : () => setChosen(open === check.topic ? null : check.topic)
              }
            />
          );
        }
        if (check.state === "failed") {
          return (
            <li
              key={check.topic}
              className="matter open failed"
              data-slide={texts.failed[check.topic].title}
            >
              <div className="matter-head">
                <div className="todo-figure">
                  <StateShape shape="bad" />
                </div>
                <h2>{texts.failed[check.topic].title}</h2>
              </div>
              <div className="matter-detail">
                <p className="muted">{texts.failed[check.topic].text}</p>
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
              </div>
            </li>
          );
        }
        return null;
      })}
    </MattersRow>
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

/** The matters loading, as many as the last time: the real cards' own classes and widths. */
export function MattersSkeleton({ count }: { count: number }) {
  if (count === 0) {
    return (
      <ul className="summary-focus calm" aria-hidden="true">
        {["60%", "45%", "52%"].map((width) => (
          <li key={width}>
            <Skeleton className="skeleton-line" width={width} />
          </li>
        ))}
      </ul>
    );
  }
  return (
    <MattersRow shares={count + 1.1} gaps={count - 1} hidden>
      {Array.from({ length: count }, (_, card) => (
        <li
          key={card}
          className={card === 0 ? "matter open" : "matter"}
          data-slide={(card + 1).toString()}
        >
          <div className="matter-head">
            <div className="todo-figure">
              <Skeleton className="skeleton-line" width="72px" />
            </div>
            <h2>
              <Skeleton className="skeleton-line" width="min(12rem, 80%)" />
            </h2>
          </div>
          {card === 0 && (
            <div className="matter-detail">
              <SkeletonLines lines={3} />
              <Skeleton height="48px" width="10rem" />
            </div>
          )}
        </li>
      ))}
    </MattersRow>
  );
}
