import { Link, useNavigate } from "@tanstack/react-router";
import { useEffect, useId, useRef, useState, type ReactNode, type SubmitEvent } from "react";
import type { MyStanding } from "../../api/generated/model";
import { Deck, Slide } from "../../components/deck/Deck";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonLines, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { findUnit } from "../communities";
import { longDay } from "../people";
import { CalmCard, MattersCard, MattersSkeleton, type Reach } from "./Matters";
import { SetupSteps } from "./SetupSteps";
import { lastStart, rememberStart } from "./startShape";
import "./summary.css";
import { texts } from "./texts";
import { useSummary, type Check, type Summary } from "./useSummary";

/** The title and the lead, from what the checks answered. */
function headline(summary: Summary): { title: string; lead: string } {
  const { checks } = summary;
  if (summary.setup) {
    const loaded = (summary.units.data?.length ?? 0) > 0;
    return { title: texts.title.setup, lead: loaded ? texts.lead.owners : texts.lead.setup };
  }
  if (summary.loading) {
    return { title: texts.title.loading, lead: "" };
  }
  const matters = checks.flatMap((check) =>
    check.state === "ready" && check.matter !== null ? [check.matter] : [],
  );
  const failed = checks.some((check) => check.state === "failed");
  if (matters.length === 0) {
    return failed
      ? { title: texts.title.unknown, lead: texts.lead.unknown }
      : { title: texts.title.calm, lead: texts.lead.calm };
  }
  const blocked = matters.some(
    (matter) => matter.kind === "coefficients" && matter.tolerance !== null,
  );
  return {
    title: texts.title.matters(matters.length),
    lead: failed ? texts.lead.partial : blocked ? texts.lead.blocked : texts.lead.matters,
  };
}

/** How many cards the matters take: one each, also what could not be read. */
const cardsOf = (checks: readonly Check[]) =>
  checks.filter((check) => check.state !== "ready" || check.matter !== null).length;

/**
 * The start of whoever administers a community (mockup "MC · 9", approved by the author
 * 2026-12-23): first what waits on them, with real data only; then the way to a unit and the
 * community in figures; the example cards last, in a closed group.
 */
export function AdminSummary({
  communityId,
  standing,
  now,
  today,
  samples,
  whoSees,
}: {
  communityId: string;
  standing: MyStanding;
  now: Date;
  /** "Martes, 22 de diciembre". */
  today: string;
  /** The example cards of the sections that are not connected yet. */
  samples: ReactNode;
  /** What each role sees, closed until asked. */
  whoSees: ReactNode;
}) {
  const summary = useSummary(communityId, standing, now);
  const heading = useRef<HTMLHeadingElement>(null);
  const reach: Reach = { communityId, manages: summary.manages, readOnly: standing.read_only };
  const { title, lead } = headline(summary);
  const [expected] = useState(() => lastStart(communityId));
  const waiting = cardsOf(summary.checks);
  // The steps of a new community are one card.
  const count = summary.setup ? 1 : waiting;
  const known = summary.setup || !summary.loading;
  useEffect(() => {
    if (known) {
      rememberStart(communityId, { kind: "matters", count });
    }
  }, [communityId, known, count]);

  return (
    <>
      <header className="summary-head">
        <h1 ref={heading} tabIndex={-1} className="scene-title">
          <span key={title} className="arriving">
            {title}
          </span>
        </h1>
        <p>
          <span className="summary-day">{today}. </span>
          <span key={lead} className="arriving">
            {lead}
          </span>
        </p>
      </header>
      {summary.sessionEnded ? (
        <p className="notice warn" role="alert">
          <StateShape shape="warn" />
          <span>
            {texts.sessionEnded} <Link to="/ingresar">{texts.signIn}</Link>
          </span>
        </p>
      ) : summary.setup ? (
        <SetupSteps
          reach={reach}
          configures={summary.configures}
          units={summary.units.data?.length ?? 0}
        />
      ) : summary.loading ? (
        <SkeletonStatus label={texts.loading}>
          <MattersSkeleton count={expected.kind === "matters" ? expected.count : 1} />
        </SkeletonStatus>
      ) : waiting === 0 ? (
        <CalmCard
          topics={summary.checks.map((check) => check.topic)}
          tolerated={summary.configures}
        />
      ) : (
        <MattersCard
          checks={summary.checks}
          reach={reach}
          onRetry={() => heading.current?.focus()}
        />
      )}
      <div className="summary-two">
        <Deck label={texts.atHand} by="peek">
          {!summary.setup && summary.manages && (
            <Slide name={texts.finder.title}>
              <UnitFinder communityId={communityId} units={summary.units} />
            </Slide>
          )}
          {!summary.setup && (
            <Slide name={texts.facts.title}>
              <Facts summary={summary} />
            </Slide>
          )}
          <Slide name={texts.more}>
            <details className="summary-samples">
              <summary>
                {texts.samples.title}
                <span className="muted">{texts.samples.hint}</span>
              </summary>
              {samples}
            </details>
            {whoSees}
          </Slide>
        </Deck>
      </div>
    </>
  );
}

/** The two cards at hand while it is not known who the person is. */
export function AtHandSkeleton() {
  return (
    <div className="summary-two" aria-hidden="true">
      <Deck label={texts.atHand} by="peek" waiting>
        {[texts.finder.title, texts.facts.title].map((title) => (
          <Slide key={title} name={title}>
            <section>
              <h2>{title}</h2>
              <SkeletonLines lines={4} />
            </section>
          </Slide>
        ))}
      </Deck>
    </div>
  );
}

function UnitFinder({ communityId, units }: { communityId: string; units: Summary["units"] }) {
  const t = texts.finder;
  const titleId = useId();
  const navigate = useNavigate();
  const [typed, setTyped] = useState({ tower: "", number: "" });
  const [problem, setProblem] = useState("");

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const tower = typed.tower.trim();
    const number = typed.number.trim();
    if (tower === "" || number === "") {
      setProblem(t.missing);
      return;
    }
    const found = findUnit(units.data ?? [], tower, number);
    if (found === undefined) {
      setProblem(t.notFound(tower, number));
      return;
    }
    void navigate({
      to: "/c/$communityId/unidades/$unitId",
      params: { communityId, unitId: found.id },
    });
  }

  const field = (name: "tower" | "number") => (
    <label className="field">
      {t[name]}
      <input
        value={typed[name]}
        autoComplete="off"
        onChange={(event) => {
          setTyped({ ...typed, [name]: event.target.value });
          setProblem("");
        }}
      />
    </label>
  );

  return (
    <section aria-labelledby={titleId}>
      <h2 id={titleId}>{t.title}</h2>
      <p className="muted">{t.hint}</p>
      <form className="summary-find" onSubmit={submit}>
        {field("tower")}
        {field("number")}
        <button type="submit" className="btn" disabled={!units.isSuccess}>
          {t.open}
        </button>
      </form>
      <output className="summary-result">{units.isError ? t.failed : problem}</output>
    </section>
  );
}

/** The community in figures. A figure that could not be read says so, never a zero. */
function Facts({ summary }: { summary: Summary }) {
  const t = texts.facts;
  const titleId = useId();
  const { units, adults, changes } = summary;
  const facts: { term: string; query: { isPending: boolean }; value: string | undefined }[] = [];
  if (summary.manages) {
    facts.push({ term: t.units, query: units, value: units.data && t.count(units.data.length) });
  }
  if (summary.configures) {
    const latest = changes.data?.[0];
    facts.push(
      { term: t.adults, query: adults, value: adults.data && t.count(adults.data.total) },
      {
        term: t.household,
        query: adults,
        value: adults.data && t.count(adults.data.unlisted_household_members),
      },
      {
        term: t.lastChange,
        query: changes,
        value: changes.data && (latest === undefined ? t.noChanges : longDay(latest.changed_at)),
      },
    );
  }
  return (
    <section aria-labelledby={titleId}>
      <h2 id={titleId}>{t.title}</h2>
      <dl className="summary-facts">
        {facts.map(({ term, query, value }) => (
          <div key={term}>
            <dt>{term}</dt>
            <dd>
              {query.isPending ? (
                <Skeleton className="skeleton-line" width="56px" />
              ) : (
                <span className="arriving">{value ?? t.unavailable}</span>
              )}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
