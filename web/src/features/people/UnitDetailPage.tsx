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
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { withComma } from "../communities/coefficient";
import { bogotaDay, initials, leaseLastDay, longDay, shortDay } from "./format";
import { PersonPicker, type PickedPerson } from "./PersonPicker";
import { describeProblem, statusOf, type Action } from "./problem";
import { texts } from "./texts";
import "../communities/communities.css";
import "./people.css";

const t = texts;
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
  const title = unit.isSuccess ? t.unit.title(unit.data.tower, unit.data.number) : t.unit.back;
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
        <p>{t.unit.intro}</p>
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
            <PeoplePanel
              communityId={communityId}
              unitId={unitId}
              people={relations.data}
              mayFind={standing.data?.permissions.includes("community.configure") === true}
            />
            <div className="unit-side deck-group">
              <Slide name={t.tabs.coefficient}>
                <CoefficientPanel communityId={communityId} unit={unit.data} />
              </Slide>
              <Slide name={t.tabs.history}>
                <CoefficientHistory communityId={communityId} unitId={unitId} />
              </Slide>
            </div>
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
          <section className="panel unit-people deck-group">
            <div className="panel-head">
              <h2>{t.unit.people}</h2>
            </div>
            {[t.unit.owners, t.unit.tenants, t.unit.household].map((title) => (
              <section key={title} className="people-group" data-slide={title}>
                <h3>{title}</h3>
                <div className="people-list">
                  <div className="person">
                    <div className="person-line">
                      <Skeleton className="skeleton-round" width="40px" height="40px" />
                      <div className="person-who">
                        <Skeleton className="skeleton-line" width="45%" />
                        <Skeleton className="skeleton-line" width="30%" />
                      </div>
                    </div>
                  </div>
                </div>
              </section>
            ))}
          </section>
          <div className="unit-side deck-group">
            <section className="panel" data-slide={t.tabs.coefficient}>
              <div className="panel-head">
                <h2>{t.coefficient.title}</h2>
              </div>
              <dl className="facts">
                {[t.coefficient.tower, t.coefficient.number, t.coefficient.coefficient].map(
                  (label) => (
                    <div key={label}>
                      <dt>{label}</dt>
                      <dd>
                        <Skeleton className="skeleton-line" width="40%" />
                      </dd>
                    </div>
                  ),
                )}
              </dl>
              <Skeleton height="48px" />
            </section>
            <section className="panel" data-slide={t.tabs.history}>
              <div className="panel-head">
                <h2>{t.coefficient.historyTitle}</h2>
              </div>
              <Skeleton className="skeleton-line" />
            </section>
          </div>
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
    <section className="panel unit-people deck-group" aria-labelledby="unit-people">
      <div className="panel-head">
        <h2 id="unit-people">{t.unit.people}</h2>
      </div>
      <Group
        closed={closed === "owner"}
        title={t.unit.owners}
        note={t.unit.registered(owners.length)}
      >
        {owners.map((person) => (
          <PersonRow
            key={person.id}
            communityId={communityId}
            unitId={unitId}
            person={person}
            onClosed={() => {
              setClosed(person.kind);
            }}
            detail={t.unit.ownerSince(longDay(person.valid_from))}
            warnClose
          />
        ))}
        {owners.length === 0 && <p className="muted">{t.unit.none}</p>}
        {owners.length < MAX_OWNERS && (
          <AddPerson
            kind="owner"
            communityId={communityId}
            unitId={unitId}
            mayFind={mayFind}
            sponsors={[]}
          />
        )}
      </Group>
      <Group
        closed={closed === "tenant"}
        title={t.unit.tenants}
        note={t.unit.registered(tenants.length)}
      >
        {tenants.map((person) => (
          <PersonRow
            key={person.id}
            communityId={communityId}
            unitId={unitId}
            person={person}
            onClosed={() => {
              setClosed(person.kind);
            }}
            detail={
              person.valid_until === null
                ? longDay(person.valid_from)
                : t.unit.lease(shortDay(person.valid_from), shortDay(leaseEnd(person.valid_until)))
            }
            tenant
          />
        ))}
        {tenants.length === 0 && <p className="muted">{t.unit.none}</p>}
        <p className="muted">{t.unit.ownerOnly}</p>
      </Group>
      <Group
        closed={closed === "household"}
        title={t.unit.household}
        note={t.unit.householdNote(household.length)}
      >
        {household.map((person) => (
          <PersonRow
            key={person.id}
            communityId={communityId}
            unitId={unitId}
            person={person}
            onClosed={() => {
              setClosed(person.kind);
            }}
            detail={t.unit.householdSince(
              longDay(person.valid_from),
              nameOf(person.sponsor_person_id),
            )}
          />
        ))}
        {household.length === 0 && <p className="muted">{t.unit.none}</p>}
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
      </Group>
    </section>
  );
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
  note,
  closed,
  children,
}: {
  title: string;
  note: string;
  /** One of its relations was just closed: said here, since the row left with its message. */
  closed: boolean;
  children: React.ReactNode;
}) {
  const id = useId();
  return (
    <section className="people-group" aria-labelledby={id} data-slide={title}>
      <h3 id={id}>
        {title} <span className="muted">{note}</span>
      </h3>
      {closed && <FeedbackLine feedback={{ ok: true, message: t.actions.closed }} />}
      <div className="people-list">{children}</div>
    </section>
  );
}

function PersonRow({
  communityId,
  unitId,
  person,
  detail,
  warnClose = false,
  tenant = false,
  onClosed,
}: {
  communityId: string;
  unitId: string;
  person: UnitPersonResponse;
  detail: string;
  warnClose?: boolean;
  tenant?: boolean;
  onClosed: () => void;
}) {
  const queryClient = useQueryClient();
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
  const state = person.is_minor
    ? { tone: "info", text: t.unit.minor }
    : person.has_account
      ? { tone: "ok", text: t.unit.withAccount }
      : { tone: "info", text: t.unit.withoutAccount };

  return (
    <div className="person">
      <div className="person-line">
        <span className="avatar" aria-hidden="true">
          {initials(person.full_name)}
        </span>
        <div className="person-who">
          <strong>{person.full_name}</strong>
          <span className="muted">{detail}</span>
        </div>
        <div className="person-state">
          <span className={`pill ${state.tone}`}>{state.text}</span>
          {person.not_renewing && <span className="pill info">{t.unit.notRenewing}</span>}
        </div>
      </div>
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
        <span className="muted">{note}</span>
        <FeedbackLine feedback={feedback} signIn={signIn} />
      </div>
    );
  }
  return (
    <form className="add-form" onSubmit={submit} aria-label={title} noValidate>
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
      </div>
      <dl className="facts">
        <div>
          <dt>{t.coefficient.tower}</dt>
          <dd>{unit.tower}</dd>
        </div>
        <div>
          <dt>{t.coefficient.number}</dt>
          <dd>{unit.number}</dd>
        </div>
        <div>
          <dt>{t.coefficient.coefficient}</dt>
          <dd>{withComma(unit.coefficient)} %</dd>
        </div>
      </dl>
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
    </section>
  );
}

function CoefficientHistory({ communityId, unitId }: { communityId: string; unitId: string }) {
  const changes = useListCoefficientChangesCommunitiesCommunityIdUnitsUnitIdCoefficientChangesGet(
    communityId,
    unitId,
  );
  return (
    <section className="panel" aria-labelledby="unit-history">
      <div className="panel-head">
        <h2 id="unit-history">{t.coefficient.historyTitle}</h2>
      </div>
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
