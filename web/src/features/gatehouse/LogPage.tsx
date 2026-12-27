import { useState } from "react";
import { useGateMovementsCommunitiesCommunityIdGatesGateIdMovementsGet } from "../../api/generated/gatehouse/gatehouse";
import { NavIcon } from "../../components/panel-nav/NavIcon";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { addDays, dayHeading, monthDay } from "../my-unit";
import { bogotaDay } from "../people";
import { AtGate, GateFrame, type Place } from "./AtGate";
import { DocumentLookup, MovementRows, iconOf } from "./Movements";
import { LoadFailure, Segments } from "./parts";
import { operateProblem } from "./problem";
import { texts } from "./texts";

const t = texts.log;
/** The most the backend gives in one answer. */
const LIMIT = 100;

type Way = "day" | "document";
type Filter = "all" | ReturnType<typeof iconOf>;

/** Screen 3.4, the "Minuta" (mockup "MC · 11"): what passed by a gate, by day or by document. */
export function LogPage() {
  return <AtGate title={t.title}>{(place) => <Log place={place} />}</AtGate>;
}

function Log({ place }: { place: Place }) {
  const { communityId, gate } = place;
  const [way, setWay] = useState<Way>("day");
  return (
    <GateFrame title={t.title} place={place}>
      <p className="muted">{t.lead}</p>
      <Segments<Way>
        legend={t.way}
        options={[
          ["day", t.byDay],
          ["document", t.byDocument],
        ]}
        value={way}
        onChange={setWay}
      />
      {way === "day" ? (
        <DayLog communityId={communityId} gateId={gate.id} />
      ) : (
        <section className="panel" aria-label={t.byDocument}>
          <DocumentLookup communityId={communityId} note={texts.movements.documentNote}>
            {(movements) => (
              <section aria-label={texts.movements.results}>
                <MovementRows communityId={communityId} movements={movements} everywhere />
              </section>
            )}
          </DocumentLookup>
        </section>
      )}
      <p className="muted">{texts.movements.privacy}</p>
    </GateFrame>
  );
}

function DayLog({ communityId, gateId }: { communityId: string; gateId: string }) {
  const [today] = useState(() => bogotaDay(new Date()));
  const [day, setDay] = useState(today);
  const [filter, setFilter] = useState<Filter>("all");
  const log = useGateMovementsCommunitiesCommunityIdGatesGateIdMovementsGet(communityId, gateId, {
    day,
    limit: LIMIT,
  });
  const shown = (log.data ?? []).filter(
    (movement) => filter === "all" || iconOf(movement.kind) === filter,
  );
  const near = day >= addDays(today, -1);
  const heading = dayHeading(day, today);

  return (
    <>
      <div className="day-stepper">
        <button
          type="button"
          className="day-step"
          aria-label={t.before}
          onClick={() => setDay(addDays(day, -1))}
        >
          <NavIcon name="down" />
        </button>
        <strong aria-live="polite">{near ? `${heading}, ${monthDay(day)}` : heading}</strong>
        <button
          type="button"
          className="day-step next"
          aria-label={t.after}
          disabled={day >= today}
          onClick={() => setDay(addDays(day, 1))}
        >
          <NavIcon name="down" />
        </button>
      </div>
      <Segments<Filter>
        chips
        legend={t.filter}
        options={[
          ["all", t.all],
          ["in", t.entries],
          ["out", t.exits],
          ["box", t.packages],
        ]}
        value={filter}
        onChange={setFilter}
      />
      <section className="panel" aria-label={texts.movements.results}>
        {log.isPending && (
          <SkeletonStatus label={texts.movements.loading}>
            <Skeleton height="56px" />
            <Skeleton height="56px" />
            <Skeleton height="56px" />
          </SkeletonStatus>
        )}
        {log.isLoadingError && (
          <LoadFailure problem={operateProblem(log.error)} onRetry={() => void log.refetch()} />
        )}
        {log.data !== undefined && shown.length === 0 && (
          <p className="muted">{log.data.length === 0 ? t.none : t.noneOfKind}</p>
        )}
        {shown.length > 0 && <MovementRows communityId={communityId} movements={shown} />}
        {log.data !== undefined && log.data.length >= LIMIT && (
          <p className="muted">{t.full(LIMIT)}</p>
        )}
      </section>
    </>
  );
}
