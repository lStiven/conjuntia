import { useState } from "react";
import {
  useUnitMovementsCommunitiesCommunityIdUnitsUnitIdMovementsGet,
  useUnitPackagesCommunitiesCommunityIdUnitsUnitIdPackagesGet,
} from "../../api/generated/gatehouse/gatehouse";
import type { PackageResponse } from "../../api/generated/model";
import { useListUnitPeopleCommunitiesCommunityIdUnitsUnitIdRelationsGet } from "../../api/generated/residents/residents";
import { Skeleton } from "../../components/skeleton/Skeleton";
import { dayHeading, momentOf, timeOf } from "./dates";
import { byDay, describeMovement } from "./movements";
import { Card, Choice, Loaded, StatePill } from "./parts";
import { texts } from "./texts";
import { isTitular } from "./units";
import { UnitScreen, type UnitContext } from "./UnitScreen";

const t = texts.packages;
/** How many the backend answers when it is not told a limit. */
const PAGE = 50;

type View = "packages" | "movements";

/** "Paquetes" (screen 2.3, mockup "MC · 7"): packages and, for owners and tenants, the log. */
export function PackagesPage() {
  return (
    <UnitScreen
      title={t.title}
      lead={(unit) => (isTitular(unit) ? t.lead : t.leadHousehold)}
      content={PackagesOfUnit}
    />
  );
}

function PackagesOfUnit(context: UnitContext) {
  const [view, setView] = useState<View>("packages");
  // The backend gives the log to owners and tenants only.
  const titular = isTitular(context.unit);
  return (
    <>
      {titular && (
        <Choice<View>
          legend={t.view}
          name="view"
          options={[
            { value: "packages", label: t.packages },
            { value: "movements", label: t.movements },
          ]}
          value={view}
          onChange={setView}
        />
      )}
      {view === "packages" ? <Packages {...context} /> : <Movements {...context} />}
      <div className="mu-notes">
        {view === "movements" && <p>{t.privacy}</p>}
        {view === "packages" && <p>{titular ? t.mailTitular : t.mailHousehold}</p>}
        <p>{t.since}</p>
      </div>
    </>
  );
}

function Packages({ communityId, unit, today }: UnitContext) {
  const packages = useUnitPackagesCommunitiesCommunityIdUnitsUnitIdPackagesGet(
    communityId,
    unit.id,
  );
  const people = useListUnitPeopleCommunitiesCommunityIdUnitsUnitIdRelationsGet(
    communityId,
    unit.id,
  );
  const receiverOf = (entry: PackageResponse) =>
    people.data === undefined
      ? t.toUnknown // still loading, or not read: never say that they left
      : (people.data.find((person) => person.person_id === entry.delivered_to)?.full_name ??
        t.toSomeone);
  return (
    <Loaded query={packages} label={t.loadingPackages} rows={3} card={t.waiting}>
      {(data) => {
        if (data.length === 0) {
          return <Empty title={t.emptyPackages} hint={t.emptyPackagesHint} />;
        }
        const waiting = data.filter((entry) => entry.delivered_at === null);
        const delivered = data.filter((entry) => entry.delivered_at !== null);
        return (
          <div className="mu-grid">
            <Card
              id="waiting"
              title={t.waiting}
              aside={<span className="muted">{t.toCollect(waiting.length)}</span>}
            >
              {waiting.length === 0 ? (
                <p className="muted">{t.nothingWaiting}</p>
              ) : (
                <>
                  <ul className="mu-rows">
                    {waiting.map((entry) => (
                      <li key={entry.id}>
                        <span className="mu-two">
                          <strong>{entry.description}</strong>
                          <span className="muted">
                            {t.arrived(momentOf(entry.received_at, today))}
                          </span>
                        </span>
                      </li>
                    ))}
                  </ul>
                  <p className="muted">{t.anyone}</p>
                </>
              )}
            </Card>
            {delivered.length > 0 && (
              <Card id="delivered" title={t.delivered}>
                <ul className="mu-rows">
                  {delivered.map((entry) => (
                    <li key={entry.id}>
                      <span className="mu-two">
                        <strong>{entry.description}</strong>
                        <span className="muted">
                          {t.to(receiverOf(entry), momentOf(entry.delivered_at ?? "", today))}
                        </span>
                      </span>
                      <StatePill shape="ok">{t.deliveredPill}</StatePill>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
            {data.length >= PAGE && <p className="muted">{t.latest(data.length)}</p>}
          </div>
        );
      }}
    </Loaded>
  );
}

function Movements({ communityId, unit, today }: UnitContext) {
  const movements = useUnitMovementsCommunitiesCommunityIdUnitsUnitIdMovementsGet(
    communityId,
    unit.id,
  );
  return (
    <Loaded
      query={movements}
      label={t.loadingMovements}
      rows={4}
      card={<Skeleton className="skeleton-line" width="8rem" />}
    >
      {(data) =>
        data.length === 0 ? (
          <Empty title={t.emptyMovements} hint={t.emptyMovementsHint} />
        ) : (
          <div className="mu-grid">
            {byDay(data).map(({ day, entries }) => (
              <Card key={day} id={`day-${day}`} title={dayHeading(day, today)}>
                <ul className="mu-rows">
                  {entries.map((entry) => {
                    const { title, detail } = describeMovement(entry);
                    return (
                      <li key={entry.event_id}>
                        <span className="mu-two">
                          <strong>{title}</strong>
                          <span className="muted">{detail}</span>
                        </span>
                        <time dateTime={entry.occurred_at}>{timeOf(entry.occurred_at)}</time>
                      </li>
                    );
                  })}
                </ul>
              </Card>
            ))}
            {data.length >= PAGE && <p className="muted">{t.latest(data.length)}</p>}
          </div>
        )
      }
    </Loaded>
  );
}

function Empty({ title, hint }: { title: string; hint: string }) {
  return (
    <div className="panel">
      <h2>{title}</h2>
      <p className="muted">{hint}</p>
    </div>
  );
}
