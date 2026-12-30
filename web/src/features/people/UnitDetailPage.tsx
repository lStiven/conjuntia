import { useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { useId, useState, type SubmitEvent } from "react";
import {
  getGetUnitCommunitiesCommunityIdUnitsUnitIdGetQueryKey,
  getListUnitsCommunitiesCommunityIdUnitsGetQueryKey,
  useGetUnitCommunitiesCommunityIdUnitsUnitIdGet,
  useUpdateUnitCoefficientCommunitiesCommunityIdUnitsUnitIdPatch,
} from "../../api/generated/communities/communities";
import type {
  DocumentType,
  PersonData,
  PersonRef,
  RegisterHouseholdRequest,
  UnitPersonResponse,
  UnitResponse,
} from "../../api/generated/model";
import {
  getListCoefficientChangesCommunitiesCommunityIdUnitsUnitIdCoefficientChangesGetQueryKey,
  getListUnitPeopleCommunitiesCommunityIdUnitsUnitIdRelationsGetQueryKey,
  useChangeLeaseEndCommunitiesCommunityIdUnitsUnitIdRelationsRelationIdLeaseEndPost,
  useCloseRelationCommunitiesCommunityIdUnitsUnitIdRelationsRelationIdClosePost,
  useCompleteLinkCommunitiesCommunityIdPeoplePersonIdInvitationPost,
  useListCoefficientChangesCommunitiesCommunityIdUnitsUnitIdCoefficientChangesGet,
  useListUnitPeopleCommunitiesCommunityIdUnitsUnitIdRelationsGet,
  useMyStandingCommunitiesCommunityIdMeGet,
  useRegisterHouseholdCommunitiesCommunityIdUnitsUnitIdHouseholdPost,
  useRegisterOwnerCommunitiesCommunityIdUnitsUnitIdOwnersPost,
} from "../../api/generated/residents/residents";
import { Deck, Slide } from "../../components/deck/Deck";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { useUnitStandingCommunitiesCommunityIdAccountStatusUnitsUnitIdStandingGet } from "../../api/generated/account-status/account-status";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { unitName, withComma } from "../communities";
import { bogotaDay, initials, leaseLastDay, shortDay } from "./format";
import { PersonPicker, type PickedPerson } from "./PersonPicker";
import { describeProblem, statusOf, type Action } from "./problem";
import { texts } from "./texts";
import "../communities/communities.css";
import "./people.css";

const t = texts;
const NOTHING_MORE: readonly string[] = [];
const MAX_OWNERS = 2;
const MAX_HOUSEHOLD = 4;
const DOCUMENT_TYPES: readonly DocumentType[] = ["CC", "CE", "TI", "PA", "PPT"];
const COEFFICIENT = /^\d{1,3}(\.\d{1,6})?$/;

type Feedback = { readonly ok: boolean; readonly message: string } | null;

function FeedbackLine({ feedback, signIn }: { feedback: Feedback; signIn?: boolean }) {
  if (feedback === null) {
    return null;
  }
  return feedback.ok ? (
    <output className="notice ok">
      <StateShape shape="ok" />
      <span>{feedback.message}</span>
    </output>
  ) : (
    <p className="notice warn" role="alert">
      <StateShape shape="warn" />
      <span>
        {feedback.message} {signIn === true && <Link to="/ingresar">{t.unit.signIn}</Link>}
      </span>
    </p>
  );
}

function failure(error: unknown, action: Action): { feedback: Feedback; signIn: boolean } {
  const problem = describeProblem(error, action);
  return { feedback: { ok: false, message: problem.message }, signIn: problem.signInInstead };
}

/**
 * One unit's people and coefficient (screen 1.2, for `units.manage`): who owns it, who rents
 * it and who is in the household, with the changes an administrator may make. The backend keeps
 * the rules (owner-only tenants, caps, leases); this screen shows its answers in Spanish.
 */
export function UnitDetailPage() {
  const { communityId, unitId } = useParams({ from: "/c/$communityId/unidades/$unitId" });
  const unit = useGetUnitCommunitiesCommunityIdUnitsUnitIdGet(communityId, unitId);
  const relations = useListUnitPeopleCommunitiesCommunityIdUnitsUnitIdRelationsGet(
    communityId,
    unitId,
  );
  const standing = useMyStandingCommunitiesCommunityIdMeGet(communityId);
  const title = unit.isSuccess ? unitName(unit.data.tower, unit.data.number) : t.unit.back;
  const heading = usePageHeading(title);

  return (
    <div className="units people">
      <nav aria-label="Ruta" className="crumb">
        <Link to="/c/$communityId/unidades" params={{ communityId }}>
          {t.unit.back}
        </Link>
      </nav>
      <header className="units-head">
        <h1 ref={heading} tabIndex={-1}>
          {title}
        </h1>
        <GoodStanding communityId={communityId} unitId={unitId} />
      </header>
      {unit.isPending || relations.isPending ? (
        <UnitSkeleton />
      ) : unit.isError || relations.isError ? (
        <LoadProblem
          error={unit.error ?? relations.error}
          retry={() => {
            void unit.refetch();
            void relations.refetch();
          }}
        />
      ) : (
        <div className="unit-grid">
          <Deck label={title} by="tabs">
            <Slide name={t.tabs.people}>
              <PeoplePanel
                communityId={communityId}
                unitId={unitId}
                people={relations.data}
                mayFind={standing.data?.permissions.includes("community.configure") === true}
              />
            </Slide>
            <Slide name={t.tabs.coefficient}>
              <CoefficientPanel communityId={communityId} unit={unit.data} />
            </Slide>
          </Deck>
        </div>
      )}
    </div>
  );
}

/**
 * The unit screen loading: the same grid and panels, with their real titles and labels, so only
 * what the data fills is grey. The number of people rows is a reasonable guess.
 */
function UnitSkeleton() {
  return (
    <SkeletonStatus label={t.unit.loading} className="skeleton-contents">
      <div className="unit-grid" aria-hidden="true">
        <Deck label={t.unit.people} by="tabs" waiting>
          <Slide name={t.tabs.people}>
            <section className="panel unit-people">
              <h2 className="sr-only">{t.unit.people}</h2>
              {[t.unit.owners, t.unit.tenants, t.unit.household].map((title) => (
                <section key={title} className="people-group">
                  <h3>{title}</h3>
                  <div className="person-line">
                    <Skeleton className="skeleton-round" width="40px" height="40px" />
                    <div className="person-who">
                      <Skeleton className="skeleton-line" width="45%" />
                      <Skeleton className="skeleton-line" width="30%" />
                    </div>
                  </div>
                </section>
              ))}
              <Skeleton height="44px" />
            </section>
          </Slide>
          <Slide name={t.tabs.coefficient}>
            <section className="panel">
              <div className="panel-head">
                <h2>{t.coefficient.title}</h2>
                <Skeleton className="skeleton-line" width="96px" />
              </div>
              <Skeleton height="48px" />
              <h3>{t.coefficient.historyTitle}</h3>
              <Skeleton className="skeleton-line" />
            </section>
          </Slide>
        </Deck>
      </div>
    </SkeletonStatus>
  );
}

function LoadProblem({ error, retry }: { error: unknown; retry: () => void }) {
  const status = statusOf(error);
  const message =
    status === 401
      ? t.problems.sessionEnded
      : status === 403
        ? t.unit.forbidden
        : status === 404 || status === 422
          ? t.unit.notFound
          : t.unit.failed;
  return (
    <>
      <p className="notice warn" role="alert">
        <StateShape shape="warn" />
        <span>{message}</span>
      </p>
      <div className="actions">
        {status === 401 ? (
          <Link to="/ingresar" className="btn main">
            {t.unit.signIn}
          </Link>
        ) : (
          status !== 403 &&
          status !== 404 &&
          status !== 422 && (
            <button type="button" className="btn" onClick={retry}>
              {t.unit.retry}
            </button>
          )
        )}
      </div>
    </>
  );
}

/** Whether the unit is up to date, and the way to what it owes. */
function GoodStanding({ communityId, unitId }: { communityId: string; unitId: string }) {
  const standing = useUnitStandingCommunitiesCommunityIdAccountStatusUnitsUnitIdStandingGet(
    communityId,
    unitId,
  );
  if (standing.isPending) {
    return (
      <SkeletonStatus label={t.standing.loading} className="unit-standing">
        <Skeleton className="skeleton-line" width="120px" />
      </SkeletonStatus>
    );
  }
  if (standing.isError) {
    return <div className="unit-standing muted">{t.standing.failed}</div>;
  }
  // Not a paragraph: a phone hides those of a screen's heading (panel-frame.css).
  return (
    <div className="unit-standing">
      {standing.data.in_good_standing ? (
        <span className="state-tag ok">
          <StateShape shape="ok" />
          {t.standing.good}
        </span>
      ) : (
        <>
          <span className="state-tag bad">
            <StateShape shape="bad" />
            {t.standing.owing}
          </span>
          <Link
            to="/c/$communityId/estado-de-cuenta"
            params={{ communityId }}
            search={{ unidad: unitId }}
          >
            {t.standing.see}
          </Link>
        </>
      )}
    </div>
  );
}

function PeoplePanel({
  communityId,
  unitId,
  people,
  mayFind,
}: {
  communityId: string;
  unitId: string;
  people: readonly UnitPersonResponse[];
  mayFind: boolean;
}) {
  const owners = people.filter((person) => person.kind === "owner");
  const tenants = people.filter((person) => person.kind === "tenant");
  const household = people.filter((person) => person.kind === "household");
  const nameOf = (personId: string | null) =>
    people.find((person) => person.person_id === personId)?.full_name ?? null;
  // While a unit is leased only the tenant sponsors household (residents/CLAUDE.md).
  const sponsors = tenants.length > 0 ? tenants : [...owners, ...tenants];
  const [closed, setClosed] = useState<UnitPersonResponse["kind"] | null>(null);
  return (
    <section className="panel unit-people" aria-labelledby="unit-people">
      <h2 id="unit-people" className="sr-only">
        {t.unit.people}
      </h2>
      <Group closed={closed === "owner"} title={t.unit.owners}>
        {owners.map((person) => (
          <PersonRow
            key={person.id}
            communityId={communityId}
            unitId={unitId}
            person={person}
            onClosed={() => {
              setClosed(person.kind);
            }}
            since={t.unit.since(shortDay(person.valid_from))}
            warnClose
          />
        ))}
        {owners.length === 0 && <p className="muted">{t.unit.none}</p>}
      </Group>
      <Group closed={closed === "tenant"} title={t.unit.tenants}>
        {tenants.map((person) => (
          <PersonRow
            key={person.id}
            communityId={communityId}
            unitId={unitId}
            person={person}
            onClosed={() => {
              setClosed(person.kind);
            }}
            since={
              person.valid_until === null
                ? t.unit.since(shortDay(person.valid_from))
                : t.unit.until(shortDay(leaseEnd(person.valid_until)))
            }
            more={[
              ...(person.valid_until === null
                ? []
                : [
                    t.unit.lease(
                      shortDay(person.valid_from),
                      shortDay(leaseEnd(person.valid_until)),
                    ),
                  ]),
              t.unit.ownerOnly,
            ]}
            tenant
          />
        ))}
        {tenants.length === 0 && <p className="muted">{t.unit.noTenants}</p>}
      </Group>
      <Group closed={closed === "household"} title={t.unit.household}>
        {household.map((person) => (
          <PersonRow
            key={person.id}
            communityId={communityId}
            unitId={unitId}
            person={person}
            onClosed={() => {
              setClosed(person.kind);
            }}
            since={t.unit.since(shortDay(person.valid_from))}
            more={sponsoredBy(nameOf(person.sponsor_person_id))}
          />
        ))}
        {household.length === 0 && <p className="muted">{t.unit.none}</p>}
      </Group>
      <div className="people-add">
        {owners.length < MAX_OWNERS && (
          <AddPerson
            kind="owner"
            communityId={communityId}
            unitId={unitId}
            mayFind={mayFind}
            sponsors={[]}
          />
        )}
        {household.length < MAX_HOUSEHOLD &&
          (sponsors.length === 0 ? (
            <p className="notice info">
              <StateShape shape="info" />
              <span>{t.add.noOwner}</span>
            </p>
          ) : (
            <AddPerson
              kind="household"
              communityId={communityId}
              unitId={unitId}
              mayFind={mayFind}
              sponsors={sponsors}
            />
          ))}
      </div>
    </section>
  );
}

function sponsoredBy(sponsor: string | null): readonly string[] {
  return sponsor === null ? [] : [t.unit.sponsoredBy(sponsor)];
}

/** The later of two `YYYY-MM-DD` days (they sort as text). */
function laterDay(a: string, b: string): string {
  return a > b ? a : b;
}

/** The calendar day before a `YYYY-MM-DD` day. */
function dayBefore(day: string): string {
  return new Date(new Date(`${day}T12:00:00Z`).getTime() - 86_400_000).toISOString().slice(0, 10);
}

/** A lease's `valid_until` is the next local midnight: the last day is the one before. */
function leaseEnd(validUntil: string): string {
  return new Date(new Date(validUntil).getTime() - 60_000).toISOString();
}

function Group({
  title,
  closed,
  children,
}: {
  title: string;
  /** One of its relations was just closed: said here, since the row left with its message. */
  closed: boolean;
  children: React.ReactNode;
}) {
  const id = useId();
  return (
    <section className="people-group" aria-labelledby={id}>
      <h3 id={id}>{title}</h3>
      {closed && <FeedbackLine feedback={{ ok: true, message: t.actions.closed }} />}
      <div className="people-list">{children}</div>
    </section>
  );
}

function PersonRow({
  communityId,
  unitId,
  person,
  since,
  more = NOTHING_MORE,
  warnClose = false,
  tenant = false,
  onClosed,
}: {
  communityId: string;
  unitId: string;
  person: UnitPersonResponse;
  /** One short line under the name. */
  since: string;
  /** What is told once the row is open. */
  more?: readonly string[];
  warnClose?: boolean;
  tenant?: boolean;
  onClosed: () => void;
}) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const actionsId = useId();
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [signIn, setSignIn] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [shortening, setShortening] = useState(false);
  const [until, setUntil] = useState("");
  // Read once when the row opens, so a re-render never moves the earliest date of the input.
  const [today] = useState(() => bogotaDay(new Date()));
  const listKey = getListUnitPeopleCommunitiesCommunityIdUnitsUnitIdRelationsGetQueryKey(
    communityId,
    unitId,
  );
  const refresh = () => queryClient.invalidateQueries({ queryKey: listKey });
  const close = useCloseRelationCommunitiesCommunityIdUnitsUnitIdRelationsRelationIdClosePost({
    mutation: {
      onSuccess: async () => {
        onClosed();
        await refresh();
      },
      onError: async (error) => {
        const problem = failure(error, "close");
        setFeedback(problem.feedback);
        setSignIn(problem.signIn);
        setConfirming(false);
        // Someone else closed it first, or the unit changed: read the list again.
        await refresh();
      },
    },
  });
  const invite = useCompleteLinkCommunitiesCommunityIdPeoplePersonIdInvitationPost({
    mutation: {
      onSuccess: (answer) => {
        setFeedback({
          ok: true,
          message: answer.outcome === "linked" ? t.actions.linked : t.actions.invited,
        });
        void refresh();
      },
      onError: (error) => {
        const problem = failure(error, "invite");
        setFeedback(problem.feedback);
        setSignIn(problem.signIn);
      },
    },
  });
  const lease = useChangeLeaseEndCommunitiesCommunityIdUnitsUnitIdRelationsRelationIdLeaseEndPost({
    mutation: {
      onSuccess: async () => {
        setFeedback({ ok: true, message: t.actions.shortened });
        setShortening(false);
        await refresh();
      },
      onError: (error) => {
        const problem = failure(error, "lease");
        setFeedback(problem.feedback);
        setSignIn(problem.signIn);
      },
    },
  });
  const busy = close.isPending || invite.isPending || lease.isPending;
  const account = person.is_minor
    ? t.unit.minor
    : person.has_account
      ? t.unit.withAccount
      : t.unit.withoutAccount;

  return (
    <div className="person">
      <button
        type="button"
        className="person-line"
        aria-expanded={open}
        aria-controls={actionsId}
        onClick={() => setOpen(!open)}
      >
        <span className="avatar" aria-hidden="true">
          {initials(person.full_name)}
        </span>
        <span className="person-who">
          <strong>{person.full_name}</strong>
          <span className="muted">
            {since} · {account}
          </span>
          {person.not_renewing && <span className="pill info">{t.unit.notRenewing}</span>}
        </span>
        <svg className="person-mark" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M6 9l6 6 6-6" />
        </svg>
      </button>
      <div id={actionsId} className="person-more" hidden={!open}>
        {more.map((line) => (
          <p key={line} className="muted">
            {line}
          </p>
        ))}
        <div className="person-actions">
          {!person.is_minor && !person.has_account && (
            <button
              type="button"
              className="btn small"
              disabled={busy}
              onClick={() => {
                setFeedback(null);
                invite.mutate({ communityId, personId: person.person_id });
              }}
            >
              {t.actions.resend}
            </button>
          )}
          {tenant && !shortening && (
            <button
              type="button"
              className="btn small"
              disabled={busy}
              onClick={() => {
                setFeedback(null);
                setShortening(true);
              }}
            >
              {t.actions.shorten}
            </button>
          )}
          {!confirming ? (
            <button
              type="button"
              className="btn small"
              disabled={busy}
              onClick={() => {
                setFeedback(null);
                setConfirming(true);
              }}
            >
              {t.actions.close}
            </button>
          ) : (
            <span className="confirm">
              {warnClose && <span className="muted">{t.actions.closeOwnerWarning}</span>}
              <button
                type="button"
                className="btn small main"
                disabled={busy}
                onClick={() => {
                  close.mutate({ communityId, unitId, relationId: person.id });
                }}
              >
                {t.actions.confirmClose}
              </button>
              <button
                type="button"
                className="btn small"
                disabled={busy}
                onClick={() => {
                  setConfirming(false);
                }}
              >
                {t.actions.cancel}
              </button>
            </span>
          )}
        </div>
        {shortening && (
          <form
            className="inline-form"
            onSubmit={(event: SubmitEvent<HTMLFormElement>) => {
              event.preventDefault();
              if (until === "") {
                return;
              }
              lease.mutate({ communityId, unitId, relationId: person.id, data: { end: until } });
            }}
          >
            <label className="field">
              {t.actions.shortenTitle}
              <input
                type="date"
                required
                value={until}
                min={laterDay(today, bogotaDay(new Date(person.valid_from)))}
                max={
                  person.valid_until === null
                    ? undefined
                    : dayBefore(leaseLastDay(person.valid_until))
                }
                onChange={(event) => {
                  setUntil(event.target.value);
                }}
              />
            </label>
            <button type="submit" className="btn main small" disabled={busy}>
              {t.actions.shortenSave}
            </button>
            <button
              type="button"
              className="btn small"
              onClick={() => {
                setShortening(false);
              }}
            >
              {t.actions.cancel}
            </button>
          </form>
        )}
        <FeedbackLine feedback={feedback} signIn={signIn} />
      </div>
    </div>
  );
}

function AddPerson({
  kind,
  communityId,
  unitId,
  mayFind,
  sponsors,
}: {
  kind: "owner" | "household";
  communityId: string;
  unitId: string;
  mayFind: boolean;
  sponsors: readonly UnitPersonResponse[];
}) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [existing, setExisting] = useState(false);
  const [picked, setPicked] = useState<PickedPerson | null>(null);
  const [fullName, setFullName] = useState("");
  const [documentType, setDocumentType] = useState<DocumentType>("CC");
  const [documentNumber, setDocumentNumber] = useState("");
  const [email, setEmail] = useState("");
  const [minor, setMinor] = useState(false);
  const [sponsor, setSponsor] = useState("");
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [signIn, setSignIn] = useState(false);
  const listKey = getListUnitPeopleCommunitiesCommunityIdUnitsUnitIdRelationsGetQueryKey(
    communityId,
    unitId,
  );
  const done = {
    onSuccess: async () => {
      setFeedback({ ok: true, message: t.add.done });
      setOpen(false);
      setPicked(null);
      setFullName("");
      setDocumentNumber("");
      setEmail("");
      setMinor(false);
      setSponsor("");
      await queryClient.invalidateQueries({ queryKey: listKey });
    },
    onError: async (error: unknown) => {
      const problem = failure(error, "register");
      setFeedback(problem.feedback);
      setSignIn(problem.signIn);
      // A 409 usually means the unit changed under us: show what it holds now.
      await queryClient.invalidateQueries({ queryKey: listKey });
    },
  };
  const owner = useRegisterOwnerCommunitiesCommunityIdUnitsUnitIdOwnersPost({ mutation: done });
  const household = useRegisterHouseholdCommunitiesCommunityIdUnitsUnitIdHouseholdPost({
    mutation: done,
  });
  const pending = owner.isPending || household.isPending;
  const title = kind === "owner" ? t.add.owner : t.add.household;
  const note = kind === "owner" ? t.add.ownerNote : t.add.householdNote;

  function person(): PersonRef | null {
    if (existing) {
      return picked === null ? null : { person_id: picked.id };
    }
    const name = fullName.trim();
    if (name === "") {
      return null;
    }
    const data: PersonData = minor
      ? { full_name: name, is_minor: true }
      : {
          full_name: name,
          is_minor: false,
          document_type: documentType,
          document_number: documentNumber.trim(),
          email: email.trim(),
        };
    if (!minor && (documentNumber.trim() === "" || email.trim() === "")) {
      return null;
    }
    return { person: data };
  }

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const who = person();
    if (who === null || pending || (kind === "household" && sponsor === "")) {
      setFeedback({ ok: false, message: t.add.missing });
      return;
    }
    setFeedback(null);
    if (kind === "owner") {
      owner.mutate({ communityId, unitId, data: who });
    } else {
      const data: RegisterHouseholdRequest = { ...who, sponsor_person_id: sponsor };
      household.mutate({ communityId, unitId, data });
    }
  }

  if (!open) {
    return (
      <div className="add">
        <button
          type="button"
          className="btn small"
          onClick={() => {
            setFeedback(null);
            setOpen(true);
          }}
        >
          {title}
        </button>
        <FeedbackLine feedback={feedback} signIn={signIn} />
      </div>
    );
  }
  return (
    <form className="add-form" onSubmit={submit} aria-label={title} noValidate>
      <h3>
        {title} <span className="muted">{note}</span>
      </h3>
      <fieldset disabled={pending}>
        <legend>{t.add.mode}</legend>
        <label className="rule-option">
          <input
            type="radio"
            name={`mode-${kind}`}
            checked={!existing}
            onChange={() => {
              setExisting(false);
            }}
          />
          {t.add.modeNew}
        </label>
        {mayFind && (
          <label className="rule-option">
            <input
              type="radio"
              name={`mode-${kind}`}
              checked={existing}
              onChange={() => {
                setExisting(true);
              }}
            />
            {t.add.modeExisting}
          </label>
        )}
      </fieldset>
      {existing ? (
        <PersonPicker communityId={communityId} value={picked} onChange={setPicked} />
      ) : (
        <>
          <label className="field">
            {t.add.fullName}
            <input
              value={fullName}
              maxLength={200}
              required
              readOnly={pending}
              onChange={(event) => {
                setFullName(event.target.value);
              }}
            />
          </label>
          {kind === "household" && (
            <label className="rule-option">
              <input
                type="checkbox"
                checked={minor}
                onChange={(event) => {
                  setMinor(event.target.checked);
                }}
              />
              {t.add.minor}
            </label>
          )}
          {!minor && (
            <>
              <label className="field">
                {t.add.documentType}
                <select
                  value={documentType}
                  onChange={(event) => {
                    const chosen = DOCUMENT_TYPES.find((type) => type === event.target.value);
                    if (chosen !== undefined) {
                      setDocumentType(chosen);
                    }
                  }}
                >
                  {DOCUMENT_TYPES.map((type) => (
                    <option key={type} value={type}>
                      {t.documentTypes[type]}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                {t.add.documentNumber}
                <input
                  value={documentNumber}
                  maxLength={30}
                  required
                  readOnly={pending}
                  onChange={(event) => {
                    setDocumentNumber(event.target.value);
                  }}
                />
              </label>
              <label className="field">
                {t.add.email}
                <input
                  type="email"
                  value={email}
                  maxLength={254}
                  required
                  readOnly={pending}
                  onChange={(event) => {
                    setEmail(event.target.value);
                  }}
                />
                <span className="muted">{t.add.emailHelp}</span>
              </label>
            </>
          )}
        </>
      )}
      {kind === "household" && (
        <label className="field">
          {t.add.sponsor}
          <select
            value={sponsor}
            required
            onChange={(event) => {
              setSponsor(event.target.value);
            }}
          >
            <option value="">{t.add.sponsorChoose}</option>
            {sponsors.map((holder) => (
              <option key={holder.id} value={holder.person_id}>
                {holder.full_name}
              </option>
            ))}
          </select>
        </label>
      )}
      <div className="actions">
        <button type="submit" className="btn main" disabled={pending}>
          {pending
            ? t.add.submitting
            : kind === "owner"
              ? t.add.submitOwner
              : t.add.submitHousehold}
        </button>
        <button
          type="button"
          className="btn"
          disabled={pending}
          onClick={() => {
            setOpen(false);
          }}
        >
          {t.add.cancel}
        </button>
      </div>
      <FeedbackLine feedback={feedback} signIn={signIn} />
    </form>
  );
}

function CoefficientPanel({ communityId, unit }: { communityId: string; unit: UnitResponse }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState("");
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [signIn, setSignIn] = useState(false);
  const save = useUpdateUnitCoefficientCommunitiesCommunityIdUnitsUnitIdPatch({
    mutation: {
      onSuccess: async (answer) => {
        setFeedback({
          ok: true,
          message: answer.changed
            ? t.coefficient.saved(withComma(answer.total_coefficient))
            : t.coefficient.unchanged,
        });
        setEditing(false);
        await Promise.all([
          queryClient.invalidateQueries({
            queryKey: getGetUnitCommunitiesCommunityIdUnitsUnitIdGetQueryKey(communityId, unit.id),
          }),
          queryClient.invalidateQueries({
            queryKey: getListUnitsCommunitiesCommunityIdUnitsGetQueryKey(communityId),
          }),
          queryClient.invalidateQueries({
            queryKey:
              getListCoefficientChangesCommunitiesCommunityIdUnitsUnitIdCoefficientChangesGetQueryKey(
                communityId,
                unit.id,
              ),
          }),
        ]);
      },
      onError: (error) => {
        const problem = failure(error, "coefficient");
        setFeedback(problem.feedback);
        setSignIn(problem.signIn);
      },
    },
  });
  const valid = COEFFICIENT.test(value.trim());

  return (
    <section className="panel" aria-labelledby="unit-data">
      <div className="panel-head">
        <h2 id="unit-data">{t.coefficient.title}</h2>
        <strong className="unit-coefficient">{withComma(unit.coefficient)} %</strong>
      </div>
      {editing ? (
        <form
          className="inline-form"
          onSubmit={(event: SubmitEvent<HTMLFormElement>) => {
            event.preventDefault();
            if (!valid || save.isPending) {
              return;
            }
            setFeedback(null);
            save.mutate({ communityId, unitId: unit.id, data: { coefficient: value.trim() } });
          }}
        >
          <label className="field">
            {t.coefficient.label}
            <input
              inputMode="decimal"
              value={value}
              maxLength={20}
              readOnly={save.isPending}
              aria-invalid={value !== "" && !valid}
              onChange={(event) => {
                setValue(event.target.value);
              }}
            />
            <span className="muted">
              {value !== "" && !valid ? t.coefficient.invalid : t.coefficient.help}
            </span>
          </label>
          <button type="submit" className="btn main small" disabled={!valid || save.isPending}>
            {save.isPending ? t.coefficient.saving : t.coefficient.save}
          </button>
          <button
            type="button"
            className="btn small"
            disabled={save.isPending}
            onClick={() => {
              setEditing(false);
            }}
          >
            {t.coefficient.cancel}
          </button>
        </form>
      ) : (
        <button
          type="button"
          className="btn"
          onClick={() => {
            setFeedback(null);
            setValue(unit.coefficient);
            setEditing(true);
          }}
        >
          {t.coefficient.change}
        </button>
      )}
      <FeedbackLine feedback={feedback} signIn={signIn} />
      <CoefficientHistory communityId={communityId} unitId={unit.id} />
    </section>
  );
}

function CoefficientHistory({ communityId, unitId }: { communityId: string; unitId: string }) {
  const changes = useListCoefficientChangesCommunitiesCommunityIdUnitsUnitIdCoefficientChangesGet(
    communityId,
    unitId,
  );
  return (
    <section className="unit-history" aria-labelledby="unit-history">
      <h3 id="unit-history">{t.coefficient.historyTitle}</h3>
      {changes.isPending ? (
        <SkeletonStatus label={t.coefficient.historyLoading}>
          <Skeleton height="18px" />
        </SkeletonStatus>
      ) : changes.isError ? (
        <p className="notice warn" role="alert">
          <StateShape shape="warn" />
          <span>{t.coefficient.historyFailed}</span>
        </p>
      ) : changes.data.length === 0 ? (
        <p className="muted">{t.coefficient.historyEmpty}</p>
      ) : (
        <ul className="feed">
          {changes.data.map((change) => (
            <li key={change.id}>
              <time dateTime={change.changed_at}>{shortDay(change.changed_at)}</time>
              <span>
                {t.coefficient.changedBy(
                  change.by_platform
                    ? t.coefficient.platform
                    : (change.changed_by_name ?? t.coefficient.someone),
                  withComma(change.previous_coefficient),
                  withComma(change.new_coefficient),
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
