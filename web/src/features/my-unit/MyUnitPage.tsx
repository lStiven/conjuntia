import { Link } from "@tanstack/react-router";
import { useUnitStandingCommunitiesCommunityIdAccountStatusUnitsUnitIdStandingGet } from "../../api/generated/account-status/account-status";
import {
  useListPassesCommunitiesCommunityIdUnitsUnitIdPassesGet,
  useListQrsCommunitiesCommunityIdUnitsUnitIdVisitorQrsGet,
  useUnitPackagesCommunitiesCommunityIdUnitsUnitIdPackagesGet,
} from "../../api/generated/gatehouse/gatehouse";
import type { PackageResponse } from "../../api/generated/model";
import { useListUnitPeopleCommunitiesCommunityIdUnitsUnitIdRelationsGet } from "../../api/generated/residents/residents";
import { Deck, Slide } from "../../components/deck/Deck";
import { StateShape } from "../../components/shapes";
import { momentOf, writtenDay } from "./dates";
import { leasesOf } from "./leases";
import { Card, Loaded, StatePill } from "./parts";
import { PersonLine } from "./PersonLine";
import { texts } from "./texts";
import { isTitular } from "./units";
import { UnitScreen, type UnitContext } from "./UnitScreen";
import { visitsOf } from "./visits";

/** "Mi unidad" (screen 2.1, mockup "MC · 7"): the resident's unit at a glance. */
export function MyUnitPage() {
  return <UnitScreen title={texts.unit.title} content={UnitAtAGlance} />;
}

function UnitAtAGlance(context: UnitContext) {
  const titular = isTitular(context.unit);
  return (
    <>
      {!titular && (
        <p className="notice info">
          <StateShape shape="info" />
          <span>{texts.unit.household}</span>
        </p>
      )}
      <div className="mu-grid mu-pairs">
        <Deck label={texts.unit.title} by="tabs">
          {titular && (
            <Slide name={texts.unit.tabs.standing}>
              <StandingCard {...context} />
            </Slide>
          )}
          <Slide name={texts.unit.tabs.packages}>
            <WaitingCard {...context} />
          </Slide>
          {titular && (
            <Slide name={texts.unit.tabs.guests}>
              <GuestsCard {...context} />
            </Slide>
          )}
          <Slide name={texts.unit.tabs.people}>
            <PeopleCard {...context} />
          </Slide>
        </Deck>
      </div>
    </>
  );
}

function StandingCard({ communityId, unit }: UnitContext) {
  const t = texts.standing;
  const standing = useUnitStandingCommunitiesCommunityIdAccountStatusUnitsUnitIdStandingGet(
    communityId,
    unit.id,
  );
  const good = standing.data?.in_good_standing;
  return (
    <Card
      id="my-standing"
      title={t.title}
      aside={
        good !== undefined && (
          <StatePill shape={good ? "ok" : "warn"}>{good ? t.good : t.owing}</StatePill>
        )
      }
    >
      <Loaded query={standing} label={t.loading}>
        {({ in_good_standing, open_items }) => (
          <>
            <p className="mu-lead">{in_good_standing ? t.none : t.open(open_items.length)}</p>
            {open_items.length > 0 && (
              <ul className="mu-rows">
                {open_items.map((item, index) => (
                  // The answer carries no id and two items may be alike: only the position tells them apart.
                  // oxlint-disable-next-line react/no-array-index-key
                  <li key={index}>
                    <span className="mu-two">
                      <strong>{t.kinds[item.kind]}</strong>
                      <span className="muted">{t.incurred(writtenDay(item.incurred_on))}</span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <p className="muted">{in_good_standing ? t.noteGood : t.noteOwing}</p>
          </>
        )}
      </Loaded>
    </Card>
  );
}

function describeWaiting(packages: readonly PackageResponse[], today: string) {
  const t = texts.waiting;
  const waiting = packages.filter((entry) => entry.delivered_at === null);
  const newest = waiting[0]; // the backend lists the newest first
  if (newest !== undefined) {
    return {
      lead: t.some(waiting.length),
      detail: t.last(momentOf(newest.received_at, today)),
    };
  }
  const delivered = packages.flatMap((entry) => entry.delivered_at ?? []).toSorted();
  const last = delivered.at(-1);
  return {
    lead: t.none,
    detail: last === undefined ? null : t.delivered(momentOf(last, today)),
  };
}

function WaitingCard({ communityId, unit, today }: UnitContext) {
  const t = texts.waiting;
  const packages = useUnitPackagesCommunitiesCommunityIdUnitsUnitIdPackagesGet(
    communityId,
    unit.id,
  );
  return (
    <Card id="my-packages" title={t.title}>
      <Loaded query={packages} label={t.loading} rows={1}>
        {(data) => {
          const { lead, detail } = describeWaiting(data, today);
          return (
            <div>
              <p className="mu-lead">{lead}</p>
              {detail !== null && <p className="muted">{detail}</p>}
            </div>
          );
        }}
      </Loaded>
      <Link to="/c/$communityId/paquetes" params={{ communityId }} className="btn">
        {isTitular(unit) ? t.seeAll : t.see}
      </Link>
    </Card>
  );
}

function GuestsCard({ communityId, unit, now }: UnitContext) {
  const t = texts.guests;
  const qrs = useListQrsCommunitiesCommunityIdUnitsUnitIdVisitorQrsGet(communityId, unit.id);
  const passes = useListPassesCommunitiesCommunityIdUnitsUnitIdPassesGet(communityId, unit.id);
  const both = {
    data:
      qrs.data !== undefined && passes.data !== undefined
        ? visitsOf(qrs.data, passes.data, now).filter((visit) => visit.state === "active")
        : undefined,
    error: qrs.error ?? passes.error,
    refetch: () => Promise.all([qrs.refetch(), passes.refetch()]),
  };
  return (
    <Card id="my-guests" title={t.title}>
      <Loaded query={both} label={t.loading} rows={1}>
        {(visits) =>
          visits.length === 0 ? (
            <p className="muted">{t.none}</p>
          ) : (
            <ul className="mu-rows">
              {visits.map((visit) => (
                <li key={visit.id}>
                  <span className="mu-two">
                    <strong>{visit.name}</strong>
                    <span className="muted">{visit.detail}</span>
                  </span>
                  <StatePill shape="ok">{texts.visitors.states.active}</StatePill>
                </li>
              ))}
            </ul>
          )
        }
      </Loaded>
      <Link to="/c/$communityId/visitantes" params={{ communityId }} className="btn main">
        {t.authorize}
      </Link>
    </Card>
  );
}

function PeopleCard({ communityId, unit, standing, today }: UnitContext) {
  const t = texts.people;
  const people = useListUnitPeopleCommunitiesCommunityIdUnitsUnitIdRelationsGet(
    communityId,
    unit.id,
  );
  const me = standing.person_id;
  return (
    <Card
      id="my-people"
      title={t.title}
      aside={
        people.data !== undefined && <span className="muted">{t.count(people.data.length)}</span>
      }
    >
      <Loaded query={people} label={t.loading} rows={3}>
        {(data) => {
          const lease = leasesOf(data, today).find((entry) => entry.personId === me);
          const mine = data.find(
            (person) => person.person_id === me && person.kind === "household",
          );
          const sponsor = data.find((person) => person.person_id === mine?.sponsor_person_id);
          return (
            <>
              {lease !== undefined && <p>{t.myLease(writtenDay(lease.end))}</p>}
              <ul className="mu-rows">
                {data.map((person) => (
                  <PersonLine key={person.id} person={person} people={data} me={me} today={today} />
                ))}
              </ul>
              {unit.kind === "household" && (
                <p className="muted">{t.leaving(sponsor?.full_name ?? null)}</p>
              )}
            </>
          );
        }}
      </Loaded>
      {isTitular(unit) && (
        <Link to="/c/$communityId/mi-unidad/personas" params={{ communityId }} className="btn">
          {unit.kind === "owner" ? t.manage : t.manageHousehold}
        </Link>
      )}
    </Card>
  );
}
