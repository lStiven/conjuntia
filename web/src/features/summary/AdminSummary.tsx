import { Link, useNavigate } from "@tanstack/react-router";
import { useId, useRef, useState, type ReactNode, type SubmitEvent } from "react";
import type { MyStanding } from "../../api/generated/model";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { findUnit } from "../communities";
import { longDay } from "../people";
import { CalmCard, MattersCard, MattersSkeleton, type Reach } from "./Matters";
import { SetupSteps } from "./SetupSteps";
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

const isCalm = (checks: readonly Check[]) =>
  checks.every((check) => check.state === "ready" && check.matter === null);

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
}: {
  communityId: string;
  standing: MyStanding;
  now: Date;
  /** "Martes, 22 de diciembre". */
  today: string;
  /** The example cards of the sections that are not connected yet. */
  samples: ReactNode;
}) {
  const summary = useSummary(communityId, standing, now);
  const heading = useRef<HTMLHeadingElement>(null);
  const reach: Reach = { communityId, manages: summary.manages, readOnly: standing.read_only };
  const { title, lead } = headline(summary);

  return (
    <>
      <header className="summary-head">
        <h1 ref={heading} tabIndex={-1}>
          {title}
        </h1>
        <p>
          {today}. {lead}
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
          <MattersSkeleton />
        </SkeletonStatus>
      ) : isCalm(summary.checks) ? (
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
      {!summary.setup && (
        <div className="summary-two">
          {summary.manages && <UnitFinder communityId={communityId} units={summary.units} />}
          <Facts summary={summary} />
        </div>
      )}
      <details className="summary-samples">
        <summary>
          {texts.samples.title}
          <span className="muted">{texts.samples.hint}</span>
        </summary>
        {samples}
      </details>
    </>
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
                (value ?? t.unavailable)
              )}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
