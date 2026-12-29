import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { UnitPersonResponse } from "../../api/generated/model";
import {
  getListUnitPeopleCommunitiesCommunityIdUnitsUnitIdRelationsGetQueryKey,
  useCloseRelationCommunitiesCommunityIdUnitsUnitIdRelationsRelationIdClosePost,
  useConfirmNotRenewingCommunitiesCommunityIdUnitsUnitIdRelationsRelationIdNotRenewingPost,
  useListUnitPeopleCommunitiesCommunityIdUnitsUnitIdRelationsGet,
} from "../../api/generated/residents/residents";
import type { Shape } from "../../components/shapes";
import { writtenDay } from "./dates";
import { leasesOf, mayDo, type Lease, type LeaseState } from "./leases";
import { Card, Confirm, Done, Loaded, Problem, StatePill } from "./parts";
import { PeoplePanel, type OpenPanel } from "./PeoplePanel";
import { PersonLine } from "./PersonLine";
import { texts } from "./texts";
import type { MyUnit } from "./units";
import { UnitScreen, type UnitContext } from "./UnitScreen";

const t = texts.manage;

/**
 * "Personas" (screen 2.1b, mockup "MC · 7"): who lives in the unit and what the person may
 * change, which is the backend's rule: whoever registered a household member removes them, only
 * an owner registers a tenant and confirms the renewal, and the household of a leased unit is
 * its tenant's.
 */
export function UnitPeoplePage() {
  return <UnitScreen title={t.title} lead={t.lead} back content={PeopleOfUnit} />;
}

function noteFor(unit: MyUnit, leased: boolean): string {
  return unit.kind === "owner" && leased ? t.notes.leased : t.notes[unit.kind];
}

function PeopleOfUnit(context: UnitContext) {
  const { communityId, unit, standing, today } = context;
  const queryClient = useQueryClient();
  const [panel, setPanel] = useState<OpenPanel | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const people = useListUnitPeopleCommunitiesCommunityIdUnitsUnitIdRelationsGet(
    communityId,
    unit.id,
  );
  const refresh = () =>
    queryClient.invalidateQueries({
      queryKey: getListUnitPeopleCommunitiesCommunityIdUnitsUnitIdRelationsGetQueryKey(
        communityId,
        unit.id,
      ),
    });
  const open = (next: OpenPanel) => {
    setDone(null);
    setPanel(next);
  };
  const me = standing.person_id;

  return (
    <>
      {done !== null && <Done>{done}</Done>}
      <Loaded query={people} label={texts.people.loading} rows={3} card={texts.people.title}>
        {(data) => {
          const leases = leasesOf(data, today);
          // A tenant follows their own lease; the owner, every one of the unit.
          const shown =
            unit.kind === "owner" ? leases : leases.filter((lease) => lease.personId === me);
          const may = mayDo(unit.kind, data);
          return (
            <div className="mu-grid">
              {shown.map((lease) => (
                <LeaseCard
                  key={lease.id}
                  lease={lease}
                  context={context}
                  onOpen={open}
                  onDone={setDone}
                  refresh={refresh}
                />
              ))}
              <Card
                id="unit-people"
                title={texts.people.title}
                aside={<span className="muted">{texts.people.count(data.length)}</span>}
              >
                <ul className="mu-rows">
                  {data.map((person) => (
                    <PersonRow
                      key={person.id}
                      person={person}
                      people={data}
                      context={context}
                      onDone={setDone}
                      refresh={refresh}
                    />
                  ))}
                </ul>
                {may.full && <p className="muted">{t.full}</p>}
                <p className="muted">{noteFor(unit, leases.length > 0)}</p>
                {(may.addHousehold || may.addTenant) && (
                  <div className="mu-actions">
                    {may.addHousehold && (
                      <button
                        type="button"
                        className="btn main"
                        onClick={() => {
                          open({ kind: "household" });
                        }}
                      >
                        {t.addHousehold}
                      </button>
                    )}
                    {may.addTenant && (
                      <button
                        type="button"
                        className="btn"
                        onClick={() => {
                          open({ kind: "tenant" });
                        }}
                      >
                        {t.addTenant}
                      </button>
                    )}
                  </div>
                )}
              </Card>
            </div>
          );
        }}
      </Loaded>
      {panel !== null && (
        <PeoplePanel
          panel={panel}
          context={context}
          refresh={refresh}
          onClose={() => {
            setPanel(null);
          }}
          onDone={(message) => {
            setPanel(null);
            setDone(message);
          }}
        />
      )}
    </>
  );
}

function PersonRow({
  person,
  people,
  context: { communityId, unit, standing, today },
  onDone,
  refresh,
}: {
  person: UnitPersonResponse;
  people: readonly UnitPersonResponse[];
  context: UnitContext;
  onDone: (message: string | null) => void;
  refresh: () => Promise<unknown>;
}) {
  const [asking, setAsking] = useState(false);
  const remove = useCloseRelationCommunitiesCommunityIdUnitsUnitIdRelationsRelationIdClosePost({
    mutation: {
      onSuccess: async () => {
        onDone(t.removed(person.full_name));
        await refresh();
      },
      onError: () => {
        setAsking(false);
        void refresh();
      },
    },
  });
  const mine = person.kind === "household" && person.sponsor_person_id === standing.person_id;
  return (
    <PersonLine person={person} people={people} me={standing.person_id} today={today}>
      {mine && !asking && (
        <button
          type="button"
          className="btn small"
          aria-label={t.removeLabel(person.full_name)}
          onClick={() => {
            onDone(null);
            remove.reset();
            setAsking(true);
          }}
        >
          {t.remove}
        </button>
      )}
      {asking && (
        <Confirm
          question={t.confirmRemove(person.full_name)}
          yes={t.yesRemove}
          no={t.no}
          busy={remove.isPending}
          onYes={() => {
            remove.mutate({ communityId, unitId: unit.id, relationId: person.id });
          }}
          onNo={() => {
            setAsking(false);
          }}
        />
      )}
      {remove.isError && <Problem error={remove.error} action="remove" />}
    </PersonLine>
  );
}

const SHAPES: Record<LeaseState, Shape> = {
  running: "ok",
  ending: "warn",
  coming: "info",
  marked: "info",
};

function LeaseCard({
  lease,
  context: { communityId, unit },
  onOpen,
  onDone,
  refresh,
}: {
  lease: Lease;
  context: UnitContext;
  onOpen: (panel: OpenPanel) => void;
  onDone: (message: string | null) => void;
  refresh: () => Promise<unknown>;
}) {
  const l = texts.lease;
  const [asking, setAsking] = useState(false);
  const mark =
    useConfirmNotRenewingCommunitiesCommunityIdUnitsUnitIdRelationsRelationIdNotRenewingPost({
      mutation: {
        onSuccess: async () => {
          setAsking(false);
          onDone(l.marked);
          await refresh();
        },
        onError: () => {
          setAsking(false);
          void refresh();
        },
      },
    });
  const owner = unit.kind === "owner";
  const end = writtenDay(lease.end);
  const renewable = owner && lease.started && lease.state !== "marked";
  return (
    <Card
      id={`lease-${lease.id}`}
      title={l.title}
      aside={<StatePill shape={SHAPES[lease.state]}>{l.states[lease.state]}</StatePill>}
    >
      <div>
        <p className="mu-lead">{l.until(end)}</p>
        <p className="muted">
          {owner ? l.who(lease.name, writtenDay(lease.start)) : l.mine(writtenDay(lease.start))}
        </p>
      </div>
      {owner && lease.state === "ending" && (
        <p className="mu-callout">{l.ending(lease.daysLeft, end)}</p>
      )}
      {!owner && <p className="muted">{l.tenantNote(end)}</p>}
      {owner && lease.state === "marked" && <p className="muted">{l.markedNote}</p>}
      {mark.isError && <Problem error={mark.error} action="lease" />}
      {asking ? (
        <Confirm
          question={l.confirm(end)}
          yes={l.yes}
          no={t.no}
          busy={mark.isPending}
          onYes={() => {
            mark.mutate({ communityId, unitId: unit.id, relationId: lease.id });
          }}
          onNo={() => {
            setAsking(false);
          }}
        />
      ) : (
        <div className="mu-actions">
          {renewable && (
            <>
              <button
                type="button"
                className="btn main"
                onClick={() => {
                  onOpen({ kind: "extend", lease });
                }}
              >
                {l.extend}
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  onDone(null);
                  mark.reset();
                  setAsking(true);
                }}
              >
                {l.notRenewing}
              </button>
            </>
          )}
          {owner && !lease.started && (
            <button
              type="button"
              className="btn"
              onClick={() => {
                onOpen({ kind: "dates", lease });
              }}
            >
              {l.dates}
            </button>
          )}
        </div>
      )}
    </Card>
  );
}
