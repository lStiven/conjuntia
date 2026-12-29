import { useQueryClient } from "@tanstack/react-query";
import { useState, type SubmitEvent } from "react";
import {
  getListPassesCommunitiesCommunityIdUnitsUnitIdPassesGetQueryKey,
  getListQrsCommunitiesCommunityIdUnitsUnitIdVisitorQrsGetQueryKey,
  useIssuePassCommunitiesCommunityIdUnitsUnitIdPassesPost,
  useIssueQrCommunitiesCommunityIdUnitsUnitIdVisitorQrsPost,
  useListPassesCommunitiesCommunityIdUnitsUnitIdPassesGet,
  useListQrsCommunitiesCommunityIdUnitsUnitIdVisitorQrsGet,
  useVoidPassCommunitiesCommunityIdUnitsUnitIdPassesPassIdVoidPost,
  useVoidQrCommunitiesCommunityIdUnitsUnitIdVisitorQrsQrIdVoidPost,
} from "../../api/generated/gatehouse/gatehouse";
import { Deck, Slide } from "../../components/deck/Deck";
import { addDays, nearDay, shortWeekday } from "./dates";
import { Card, Choice, Confirm, Done, Loaded, Problem, StatePill } from "./parts";
import { texts } from "./texts";
import { UnitScreen, type UnitContext } from "./UnitScreen";
import { VisitCode } from "./VisitCode";
import { visitOfPass, visitOfQr, visitsOf, type Visit, type VisitKind } from "./visits";

const t = texts.visitors;
/** A code or a pass starts today or up to this many days ahead (gatehouse rules). */
const DAYS_AHEAD = 7;

/** "Visitantes" (screen 2.2, mockup "MC · 7"), for the unit's owners and tenants. */
export function VisitorsPage() {
  return <UnitScreen title={t.title} lead={t.lead} titularsOnly content={VisitorsOfUnit} />;
}

function VisitorsOfUnit(context: UnitContext) {
  const { communityId, unit, now } = context;
  const queryClient = useQueryClient();
  const [issued, setIssued] = useState<Visit | null>(null);
  const [voided, setVoided] = useState<string | null>(null);
  const qrs = useListQrsCommunitiesCommunityIdUnitsUnitIdVisitorQrsGet(communityId, unit.id);
  const passes = useListPassesCommunitiesCommunityIdUnitsUnitIdPassesGet(communityId, unit.id);
  const refresh = () =>
    Promise.all([
      queryClient.invalidateQueries({
        queryKey: getListQrsCommunitiesCommunityIdUnitsUnitIdVisitorQrsGetQueryKey(
          communityId,
          unit.id,
        ),
      }),
      queryClient.invalidateQueries({
        queryKey: getListPassesCommunitiesCommunityIdUnitsUnitIdPassesGetQueryKey(
          communityId,
          unit.id,
        ),
      }),
    ]);
  const visits = {
    data:
      qrs.data !== undefined && passes.data !== undefined
        ? visitsOf(qrs.data, passes.data, now)
        : undefined,
    error: qrs.error ?? passes.error,
    refetch: refresh,
  };

  return (
    <div className="mu-grid">
      <Deck label={t.title} by="tabs">
        <Slide name={t.tabs.create}>
          {issued === null ? (
            <NewVisit
              context={context}
              onIssued={(visit) => {
                setVoided(null);
                setIssued(visit);
              }}
              refresh={refresh}
            />
          ) : (
            <Ticket
              visit={issued}
              onAnother={() => {
                setIssued(null);
              }}
            />
          )}
        </Slide>
        <Slide name={t.tabs.list}>
          <div className="mu-stack">
            {voided !== null && <Done>{t.voided(voided)}</Done>}
            <Loaded query={visits} label={t.loading} card={t.active}>
              {(all) => (
                <VisitLists
                  all={all}
                  context={context}
                  refresh={refresh}
                  onVoided={(visit) => {
                    setVoided(visit.name);
                    // The ticket on screen would still look like it works.
                    setIssued((shown) => (shown?.id === visit.id ? null : shown));
                  }}
                />
              )}
            </Loaded>
          </div>
        </Slide>
      </Deck>
    </div>
  );
}

function NewVisit({
  context: { communityId, unit, standing, now, today },
  onIssued,
  refresh,
}: {
  context: UnitContext;
  onIssued: (visit: Visit) => void;
  refresh: () => Promise<unknown>;
}) {
  const [kind, setKind] = useState<VisitKind>("qr");
  const [name, setName] = useState("");
  const [day, setDay] = useState(today);
  const [missing, setMissing] = useState(false);
  // An answer that never came may still have made the code, so a failure reads the lists too.
  const onError = () => {
    void refresh();
  };
  const qr = useIssueQrCommunitiesCommunityIdUnitsUnitIdVisitorQrsPost({
    mutation: {
      onError,
      onSuccess: async (answer) => {
        onIssued(visitOfQr(answer, now));
        await refresh();
      },
    },
  });
  const pass = useIssuePassCommunitiesCommunityIdUnitsUnitIdPassesPost({
    mutation: {
      onError,
      onSuccess: async (answer) => {
        onIssued(visitOfPass(answer, now));
        await refresh();
      },
    },
  });
  const pending = qr.isPending || pass.isPending;
  const error = qr.error ?? pass.error;
  const forgetErrors = () => {
    qr.reset();
    pass.reset();
  };

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const visitor = name.trim();
    setMissing(visitor === "");
    if (visitor === "" || pending) {
      return;
    }
    forgetErrors();
    if (kind === "qr") {
      qr.mutate({
        communityId,
        unitId: unit.id,
        data: { visitor_name: visitor, valid_on: day },
      });
    } else {
      pass.mutate({
        communityId,
        unitId: unit.id,
        data: { visitor_name: visitor, first_day: day },
      });
    }
  }

  const days = Array.from({ length: DAYS_AHEAD + 1 }, (_, ahead) => addDays(today, ahead));
  return (
    <Card id="new-visit" title={t.create}>
      <form className="mu-form" onSubmit={submit} aria-labelledby="new-visit" noValidate>
        <Choice<VisitKind>
          legend={t.kind}
          name="kind"
          options={[
            { value: "qr", label: t.qr },
            { value: "pass", label: t.pass },
          ]}
          value={kind}
          onChange={(next) => {
            forgetErrors();
            setKind(next);
          }}
          disabled={pending}
        />
        <p className="muted">
          {kind === "qr" ? t.qrHint : t.passHint(standing.temporary_pass_days)}
        </p>
        <label className="field">
          {t.name}
          <input
            value={name}
            maxLength={100}
            autoComplete="off"
            readOnly={pending}
            aria-invalid={missing}
            onChange={(event) => {
              setMissing(false);
              setName(event.target.value);
            }}
          />
          <span className="muted">{t.nameHint}</span>
        </label>
        {missing && (
          <p className="mu-error" role="alert">
            {t.nameMissing}
          </p>
        )}
        <Choice
          legend={kind === "qr" ? t.qrDay : t.passDay}
          name="day"
          className="mu-days"
          options={days.map((value) => ({
            value,
            label: (
              <>
                <span className="sr-only">
                  {value === today ? `${t.today}, ${nearDay(value)}` : nearDay(value)}
                </span>
                <span aria-hidden="true">{value === today ? t.today : shortWeekday(value)}</span>
                <b aria-hidden="true">{Number(value.slice(8))}</b>
              </>
            ),
          }))}
          value={day}
          onChange={setDay}
          disabled={pending}
        />
        <p className="muted">{t.dayHint}</p>
        {error !== null && <Problem error={error} action="issue" />}
        <button type="submit" className="btn main" disabled={pending}>
          {pending ? t.creating : kind === "qr" ? t.submitQr : t.submitPass}
        </button>
      </form>
    </Card>
  );
}

function Ticket({ visit, onAnother }: { visit: Visit; onAnother: () => void }) {
  return (
    <section className="panel mu-ticket" aria-labelledby="ticket">
      <output className="mu-ticket-head">
        <StatePill shape="ok">{t.ready}</StatePill>
        <span className="muted">{visit.kind === "qr" ? t.qr : t.pass}</span>
      </output>
      <div>
        <h2 id="ticket">{visit.name}</h2>
        <p className="muted">{visit.terms}</p>
      </div>
      {visit.code !== null && <VisitCode visit={visit} code={visit.code} />}
      <button type="button" className="btn" onClick={onAnother}>
        {t.another}
      </button>
    </section>
  );
}

function VisitLists({
  all,
  context,
  refresh,
  onVoided,
}: {
  all: readonly Visit[];
  context: UnitContext;
  refresh: () => Promise<unknown>;
  onVoided: (visit: Visit) => void;
}) {
  const active = all.filter((visit) => visit.state === "active");
  const past = all.filter((visit) => visit.state !== "active");
  return (
    <>
      <Card
        id="active-visits"
        title={t.active}
        aside={<span className="muted">{t.activeCount(active.length)}</span>}
      >
        {active.length === 0 ? (
          <p className="muted">{texts.guests.none}</p>
        ) : (
          <ul className="mu-rows">
            {active.map((visit) => (
              <ActiveVisit
                key={visit.id}
                visit={visit}
                context={context}
                refresh={refresh}
                onVoided={onVoided}
              />
            ))}
          </ul>
        )}
      </Card>
      {past.length > 0 && (
        <Card id="past-visits" title={t.past} aside={<span className="muted">{t.pastHint}</span>}>
          <ul className="mu-rows">
            {past.map((visit) => (
              <li key={visit.id}>
                <span className="mu-two">
                  <strong>{visit.name}</strong>
                  <span className="muted">{visit.detail}</span>
                </span>
                <StatePill shape="info">{t.states[visit.state]}</StatePill>
              </li>
            ))}
          </ul>
          <p className="muted">{t.pastNote}</p>
        </Card>
      )}
    </>
  );
}

/** A code or pass that still works: opening it shows its code, and from there it is voided. */
function ActiveVisit({
  visit,
  context: { communityId, unit },
  refresh,
  onVoided,
}: {
  visit: Visit;
  context: UnitContext;
  refresh: () => Promise<unknown>;
  onVoided: (visit: Visit) => void;
}) {
  const [open, setOpen] = useState(false);
  const [asking, setAsking] = useState(false);
  const mutation = {
    onSuccess: async () => {
      onVoided(visit);
      await refresh();
    },
    onError: () => {
      setAsking(false);
      void refresh();
    },
  };
  const qr = useVoidQrCommunitiesCommunityIdUnitsUnitIdVisitorQrsQrIdVoidPost({ mutation });
  const pass = useVoidPassCommunitiesCommunityIdUnitsUnitIdPassesPassIdVoidPost({ mutation });
  const error = qr.error ?? pass.error;
  const panelId = `visit-${visit.id}`;
  return (
    <li className="mu-foldable">
      <button
        type="button"
        className="mu-fold"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => {
          setOpen(!open);
          setAsking(false);
        }}
      >
        <span className="mu-two">
          <strong>{visit.name}</strong>
          <span className="muted">{visit.detail}</span>
        </span>
        <StatePill shape="ok">{t.states.active}</StatePill>
      </button>
      <div id={panelId} hidden={!open} className="mu-folded">
        {open && visit.code !== null && <VisitCode visit={visit} code={visit.code} />}
        {error !== null && <Problem error={error} action="void" />}
        {asking ? (
          <Confirm
            question={t.confirmVoid(visit.kind, visit.name)}
            yes={t.yesVoid}
            no={t.no}
            busy={qr.isPending || pass.isPending}
            onYes={() => {
              if (visit.kind === "qr") {
                qr.mutate({ communityId, unitId: unit.id, qrId: visit.id });
              } else {
                pass.mutate({ communityId, unitId: unit.id, passId: visit.id });
              }
            }}
            onNo={() => {
              setAsking(false);
            }}
          />
        ) : (
          <button
            type="button"
            className="btn small mu-danger"
            onClick={() => {
              setAsking(true);
            }}
          >
            {t.void}
          </button>
        )}
      </div>
    </li>
  );
}
