import { Link } from "@tanstack/react-router";
import { useId, useState, type ReactNode, type SubmitEvent } from "react";
import {
  useGateMovementsCommunitiesCommunityIdGatesGateIdMovementsGet,
  useGateUnitsCommunitiesCommunityIdGateUnitsGet,
  useMovementsByDocumentCommunitiesCommunityIdGateMovementsByDocumentPost,
} from "../../api/generated/gatehouse/gatehouse";
import type { StaffMovementResponse } from "../../api/generated/model";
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
/** The most the backend gives in one answer. */
export const DOCUMENT_LIMIT = 100;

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

/** The three sorts of movement the staff tells apart. */
export function iconOf(kind: string): "in" | "out" | "box" {
  if (kind === "package" || kind === "handover") {
    return "box";
  }
  return kind === "exit" ? "out" : "in";
}

export function MovementRows({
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
export function LatestMovements({ communityId, gateId }: { communityId: string; gateId: string }) {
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
        <Link to="/c/$communityId/porteria/minuta" params={{ communityId }} className="door-link">
          {t.seeLog}
        </Link>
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
 * Finds a visitor's movements in every gate by their document (mockup "MC · 11"), for the
 * "Minuta" and for erasing their data. `children` draws what was found, never an empty list.
 * The document is never kept: the request leaves the cache with the screen.
 */
export function DocumentLookup({
  communityId,
  note,
  children,
}: {
  communityId: string;
  note: string;
  children: (movements: readonly StaffMovementResponse[], clear: () => void) => ReactNode;
}) {
  const id = useId();
  const [written, setWritten] = useState("");
  const [invalid, setInvalid] = useState(false);
  const search = useMovementsByDocumentCommunitiesCommunityIdGateMovementsByDocumentPost({
    mutation: { gcTime: 0 },
  });

  function write(document: string) {
    setInvalid(false);
    search.reset(); // what is shown is always of the document written
    setWritten(document);
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    const document = written.trim();
    if (DOCUMENT.test(document)) {
      search.mutate({ communityId, data: { document }, params: { limit: DOCUMENT_LIMIT } });
    } else {
      setInvalid(true);
    }
  }

  return (
    <>
      <form className="field gate-form" onSubmit={submit} noValidate>
        <label htmlFor={id}>{t.document}</label>
        <div className="gate-line">
          <input
            id={id}
            value={written}
            autoComplete="off"
            readOnly={search.isPending}
            aria-invalid={invalid}
            aria-describedby={invalid ? `${id}-error ${id}-note` : `${id}-note`}
            onChange={(event) => write(event.target.value)}
          />
          <button type="submit" className="btn main" disabled={search.isPending}>
            {search.isPending ? t.searching : t.submit}
          </button>
        </div>
        {invalid && (
          <p id={`${id}-error`} className="gate-error" role="alert">
            {texts.form.missing.document}
          </p>
        )}
        <span id={`${id}-note`} className="muted">
          {note}
        </span>
      </form>
      {search.error !== null && <ProblemNotice problem={operateProblem(search.error)} />}
      {search.data?.length === 0 && <output className="muted">{t.noResults}</output>}
      {search.data !== undefined &&
        search.data.length > 0 &&
        children(search.data, () => write(""))}
    </>
  );
}
