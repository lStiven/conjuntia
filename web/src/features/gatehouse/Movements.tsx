import { useId, useState, type SubmitEvent } from "react";
import {
  useGateMovementsCommunitiesCommunityIdGatesGateIdMovementsGet,
  useGateUnitsCommunitiesCommunityIdGateUnitsGet,
  useMovementsByDocumentCommunitiesCommunityIdGateMovementsByDocumentPost,
} from "../../api/generated/gatehouse/gatehouse";
import type { StaffMovementResponse } from "../../api/generated/model";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { momentOf, timeOf } from "../my-unit";
import { bogotaDay } from "../people";
import { DOCUMENT } from "./crossing";
import { GateGlyph, LoadFailure, ProblemNotice } from "./parts";
import { operateProblem } from "./problem";
import { texts } from "./texts";

const t = texts.movements;
const HOW: Readonly<Record<string, string>> = t.how;
const LATEST = 3;

/** What a line of the gate log says to the gate staff. */
function describe({ kind, via }: StaffMovementResponse): string {
  if (kind === "package" || kind === "handover") {
    return t[kind];
  }
  const verb = kind === "exit" ? t.left : t.entered;
  if (via === "household") {
    return t.resident(verb);
  }
  const how = HOW[via];
  return how === undefined ? verb : `${verb} ${how}`;
}

function iconOf(kind: string) {
  if (kind === "package" || kind === "handover") {
    return "box";
  }
  return kind === "exit" ? "out" : "in";
}

function MovementRows({
  communityId,
  movements,
  everywhere = false,
}: {
  communityId: string;
  movements: readonly StaffMovementResponse[];
  /** They come from several gates and days: each line says which. */
  everywhere?: boolean;
}) {
  const units = useGateUnitsCommunitiesCommunityIdGateUnitsGet(communityId);
  const names = new Map(
    (units.data ?? []).map((unit) => [unit.id, texts.unit(unit.tower, unit.number)]),
  );
  const [today] = useState(() => bogotaDay(new Date()));
  const pending = units.isPending;
  return (
    <ul className={everywhere ? "gate-rows movement-rows everywhere" : "gate-rows movement-rows"}>
      {movements.map((movement) => (
        <li key={movement.event_id}>
          <GateGlyph icon={iconOf(movement.kind)} />
          <div>
            {pending ? (
              <Skeleton className="skeleton-line" width="60%" />
            ) : (
              <strong>{names.get(movement.unit_id) ?? texts.unknownUnit}</strong>
            )}
            <span className="muted">
              {describe(movement)}
              {everywhere && ` · ${movement.gate_name}`}
            </span>
          </div>
          <time dateTime={movement.occurred_at}>
            {everywhere ? momentOf(movement.occurred_at, today) : timeOf(movement.occurred_at)}
          </time>
        </li>
      ))}
    </ul>
  );
}

/** "Lo último aquí": today's last movements of this gate. */
export function LatestMovements({
  communityId,
  gateId,
  onSearch,
}: {
  communityId: string;
  gateId: string;
  onSearch: () => void;
}) {
  const id = useId();
  const [day] = useState(() => bogotaDay(new Date()));
  const latest = useGateMovementsCommunitiesCommunityIdGatesGateIdMovementsGet(
    communityId,
    gateId,
    { day, limit: LATEST },
  );
  return (
    <section className="panel door-latest" aria-labelledby={id}>
      <div className="panel-head">
        <h2 id={id}>{t.latest}</h2>
        <button type="button" className="door-link" onClick={onSearch}>
          {t.search}
        </button>
      </div>
      {latest.isPending && (
        <SkeletonStatus label={t.loading}>
          <Skeleton height="56px" />
        </SkeletonStatus>
      )}
      {latest.isLoadingError && (
        <LoadFailure problem={operateProblem(latest.error)} onRetry={() => void latest.refetch()} />
      )}
      {latest.data?.length === 0 && <p className="muted">{t.none}</p>}
      {latest.data !== undefined && latest.data.length > 0 && (
        <MovementRows communityId={communityId} movements={latest.data} />
      )}
    </section>
  );
}

/**
 * A visitor's movements by their document (mockup "MC · 11", "Por documento"). It becomes a tab
 * of the "Minuta" when that screen arrives. The document is never kept: the request leaves the
 * cache with the screen.
 */
export function DocumentSearch({
  communityId,
  onHome,
}: {
  communityId: string;
  onHome: () => void;
}) {
  const id = useId();
  const heading = usePageHeading(t.searchTitle);
  const [written, setWritten] = useState("");
  const [invalid, setInvalid] = useState(false);
  const search = useMovementsByDocumentCommunitiesCommunityIdGateMovementsByDocumentPost({
    mutation: { gcTime: 0 },
  });

  function submit(event: SubmitEvent) {
    event.preventDefault();
    const document = written.trim();
    if (DOCUMENT.test(document)) {
      search.mutate({ communityId, data: { document } });
    } else {
      setInvalid(true);
    }
  }

  return (
    <div className="door-step">
      <header className="units-head">
        <h1 ref={heading} tabIndex={-1}>
          {t.searchTitle}
        </h1>
        <p>{t.searchLead}</p>
      </header>
      <form className="panel field" onSubmit={submit} noValidate>
        <label htmlFor={id}>{t.document}</label>
        <input
          id={id}
          value={written}
          autoComplete="off"
          readOnly={search.isPending}
          aria-invalid={invalid}
          aria-describedby={invalid ? `${id}-error ${id}-note` : `${id}-note`}
          onChange={(event) => {
            setInvalid(false);
            search.reset(); // what is shown is always of the document written
            setWritten(event.target.value);
          }}
        />
        {invalid && (
          <p id={`${id}-error`} className="gate-error" role="alert">
            {texts.form.missing.document}
          </p>
        )}
        <span id={`${id}-note`} className="muted">
          {t.documentNote}
        </span>
        <button type="submit" className="btn main" disabled={search.isPending}>
          {search.isPending ? t.searching : t.submit}
        </button>
      </form>
      {search.error !== null && <ProblemNotice problem={operateProblem(search.error)} />}
      {search.data !== undefined && (
        <section className="panel" aria-label={t.results}>
          {search.data.length === 0 ? (
            <output className="muted">{t.noResults}</output>
          ) : (
            <MovementRows communityId={communityId} movements={search.data} everywhere />
          )}
        </section>
      )}
      <p className="muted">{t.privacy}</p>
      <button type="button" className="btn" onClick={onHome}>
        {texts.back}
      </button>
    </div>
  );
}
