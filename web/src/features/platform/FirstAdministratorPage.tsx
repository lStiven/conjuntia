import { Link, useParams } from "@tanstack/react-router";
import { useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { useGetCommunityCommunitiesCommunityIdGet } from "../../api/generated/communities/communities";
import { useInviteIdentityInvitationsPost } from "../../api/generated/identity/identity";
import type { CommunityResponse, DocumentType } from "../../api/generated/model";
import { useCreateFirstAdministratorCommunitiesCommunityIdAdministratorsPost } from "../../api/generated/residents/residents";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import {
  describeAssignError,
  describeInviteError,
  hasAccountAlready,
  type OnboardingProblem,
} from "./onboardingProblem";
import { OnboardingSteps, ProblemNotice } from "./OnboardingParts";
import "./platform.css";
import { texts } from "./texts";

const t = texts.administrator;

const DOCUMENT_TYPES = ["CC", "CE", "TI", "PA", "PPT"] as const satisfies readonly DocumentType[];

const EXPIRY = new Intl.DateTimeFormat("es-CO", {
  dateStyle: "long",
  timeStyle: "short",
  timeZone: "America/Bogota",
});

interface Person {
  readonly full_name: string;
  readonly document_type: DocumentType;
  readonly document_number: string;
  readonly email: string;
}

function sameAddress(a: string, b: string): boolean {
  return a.trim().toLowerCase() === b.trim().toLowerCase();
}

function isDocumentType(value: unknown): value is DocumentType {
  return DOCUMENT_TYPES.some((type) => type === value);
}

function personFrom(form: FormData): Person {
  const text = (name: string) => {
    const value = form.get(name);
    return typeof value === "string" ? value.trim() : "";
  };
  const type = form.get("document_type");
  return {
    full_name: text("full_name"),
    document_type: isDocumentType(type) ? type : "CC",
    document_number: text("document_number"),
    email: text("email"),
  };
}

type Stage =
  | { readonly kind: "form" }
  | { readonly kind: "invited"; readonly email: string; readonly expiresAt: string }
  | { readonly kind: "done"; readonly name: string };

/**
 * Screen 1.0, step 2 (approved Fase 1 mockup): the platform names the community's first
 * administrator. The backend links only an address that already has an account, so the button
 * first invites the address: a 201 means the person has no account yet and must activate it (the
 * page says so and offers "assign" and "resend" apart, because a new invitation replaces the
 * previous link); a 409 means the account exists, and the person is assigned at once. The
 * assignment's 409 names three causes in one English text, so its message names all three.
 */
export function FirstAdministratorPage() {
  const { communityId } = useParams({ from: "/plataforma/crear/$communityId" });
  const community = useGetCommunityCommunitiesCommunityIdGet(communityId);
  const heading = usePageHeading(t.title);

  return (
    <div className="onboard">
      <header className="onboard-head">
        <h1 ref={heading} tabIndex={-1}>
          {t.title}
        </h1>
        <p>{t.intro}</p>
      </header>
      <OnboardingSteps current={2} />
      {community.isPending && (
        <SkeletonStatus label={t.loading} className="skeleton-contents">
          <div className="onboard-grid">
            <section className="card onboard-card wide" aria-hidden="true">
              <h2>{t.formTitle}</h2>
              <div className="onboard-form">
                <div className="field">
                  {t.fullName}
                  <Skeleton height="48px" />
                </div>
                <div className="onboard-pair">
                  <div className="field">
                    {t.documentNumber}
                    <Skeleton height="48px" />
                  </div>
                  <div className="field">
                    {t.email}
                    <Skeleton height="48px" />
                  </div>
                </div>
                <div className="onboard-actions">
                  <Skeleton width="180px" height="44px" />
                </div>
              </div>
            </section>
            <section className="card onboard-card narrow" aria-hidden="true">
              <h2>{t.summaryTitle}</h2>
              <dl className="onboard-facts">
                {[t.factName, t.factNit, t.factCity, t.factAddress].map((fact) => (
                  <div key={fact}>
                    <dt>{fact}</dt>
                    <dd>
                      <Skeleton className="skeleton-line" width="70%" />
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
          </div>
        </SkeletonStatus>
      )}
      {community.isError && (
        <CommunityLoadError error={community.error} retry={() => void community.refetch()} />
      )}
      {community.isSuccess && <AdministratorForm key={communityId} community={community.data} />}
    </div>
  );
}

function CommunityLoadError({ error, retry }: { error: unknown; retry: () => void }) {
  const status = error instanceof ApiError ? error.status : null;
  const message =
    status === 401
      ? texts.problems.sessionEnded
      : status === 403
        ? texts.problems.forbidden
        : status === 404 || status === 422
          ? t.notFound
          : t.loadFailed;
  return (
    <>
      <p className="notice warn" role="alert">
        <StateShape shape="warn" />
        <span>{message}</span>
      </p>
      <div className="onboard-actions">
        {status === 401 ? (
          <Link to="/ingresar" className="btn main">
            {texts.shell.signIn}
          </Link>
        ) : status === 403 || status === 404 || status === 422 ? (
          <Link to="/plataforma" className="btn">
            {texts.home.back}
          </Link>
        ) : (
          <button type="button" className="btn" onClick={retry}>
            {texts.shell.retry}
          </button>
        )}
      </div>
    </>
  );
}

function AdministratorForm({ community }: { community: CommunityResponse }) {
  const [stage, setStage] = useState<Stage>({ kind: "form" });
  const [problem, setProblem] = useState<OnboardingProblem | null>(null);
  const invite = useInviteIdentityInvitationsPost();
  const assign = useCreateFirstAdministratorCommunitiesCommunityIdAdministratorsPost();
  // Set in the same tick as the click: the mutations' `isPending` arrives a render later, and a
  // second invitation would replace the link the first one sent.
  const inFlight = useRef(false);
  const [working, setWorking] = useState(false);
  const busy = working || invite.isPending || assign.isPending;

  async function assignPerson(person: Person) {
    try {
      await assign.mutateAsync({ communityId: community.id, data: person });
      setStage({ kind: "done", name: person.full_name });
    } catch (error) {
      setProblem(describeAssignError(error));
    }
  }

  async function invitePerson(person: Person): Promise<"invited" | "has-account" | "failed"> {
    try {
      const invitation = await invite.mutateAsync({
        data: { email: person.email, full_name: person.full_name },
      });
      setStage({ kind: "invited", email: invitation.email, expiresAt: invitation.expires_at });
      return "invited";
    } catch (error) {
      if (hasAccountAlready(error)) {
        return "has-account";
      }
      setProblem(describeInviteError(error));
      return "failed";
    }
  }

  async function run(person: Person, action: "assign" | "resend") {
    // Once this address is invited, "assign" goes straight to the assignment: inviting again
    // would replace the link the person may be about to open. A changed address is invited.
    if (action === "assign" && stage.kind === "invited" && sameAddress(stage.email, person.email)) {
      await assignPerson(person);
      return;
    }
    const invited = await invitePerson(person);
    if (invited !== "has-account") {
      return;
    }
    if (action === "resend") {
      // "Reenviar" never assigns: the address has an account now, so the person says so.
      setProblem({ message: t.resendHasAccount, signIn: false });
      return;
    }
    await assignPerson(person);
  }

  async function submit(person: Person, action: "assign" | "resend") {
    if (inFlight.current) {
      return;
    }
    inFlight.current = true;
    setWorking(true);
    setProblem(null);
    try {
      await run(person, action);
    } finally {
      inFlight.current = false;
      setWorking(false);
    }
  }

  if (stage.kind === "done") {
    return (
      <section className="card onboard-card" aria-labelledby="administrator-done">
        <h2 id="administrator-done" ref={(node) => node?.focus()} tabIndex={-1}>
          {t.doneTitle}
        </h2>
        <p className="notice ok">
          <StateShape shape="ok" />
          <span>{t.done(stage.name, community.name)}</span>
        </p>
        <div className="onboard-actions">
          <Link to="/c/$communityId" params={{ communityId: community.id }} className="btn main">
            {t.enter}
          </Link>
          <Link to="/plataforma/crear" className="btn">
            {t.another}
          </Link>
        </div>
      </section>
    );
  }

  return (
    <div className="onboard-grid">
      <section className="card onboard-card wide" aria-labelledby="person-form">
        <h2 id="person-form">{t.formTitle}</h2>
        <form
          className="onboard-form"
          onSubmit={(event) => {
            event.preventDefault();
            void submit(personFrom(new FormData(event.currentTarget)), "assign");
          }}
        >
          {/* Always mounted, so the invitation is announced when it appears. */}
          <output className="onboard-status">
            {stage.kind === "invited" && (
              <span className="notice info">
                <StateShape shape="info" />
                <span>
                  {t.invited(stage.email, EXPIRY.format(new Date(stage.expiresAt)))}{" "}
                  <span className="muted">{t.invitedNote}</span>
                </span>
              </span>
            )}
          </output>
          {problem !== null && <ProblemNotice problem={problem} />}
          <label className="field">
            {t.fullName}
            <input name="full_name" autoComplete="name" maxLength={200} required />
          </label>
          <fieldset className="onboard-choice">
            <legend>{t.documentType}</legend>
            <div className="onboard-options">
              {DOCUMENT_TYPES.map((type) => (
                <label key={type} className="onboard-option">
                  <input
                    type="radio"
                    name="document_type"
                    value={type}
                    defaultChecked={type === "CC"}
                  />
                  {t.documentTypes[type]}
                </label>
              ))}
            </div>
          </fieldset>
          <div className="onboard-pair">
            <label className="field">
              {t.documentNumber}
              <input name="document_number" maxLength={30} required />
            </label>
            <div className="onboard-field">
              <label className="field">
                {t.email}
                <input
                  type="email"
                  name="email"
                  autoComplete="email"
                  maxLength={254}
                  required
                  aria-describedby="email-hint"
                />
              </label>
              <span id="email-hint" className="hint">
                {t.emailHint}
              </span>
            </div>
          </div>
          <div className="onboard-actions">
            <button type="submit" className="btn main" disabled={busy} aria-busy={busy}>
              {busy ? t.submitting : t.submit}
            </button>
            {stage.kind === "invited" && (
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={(event) => {
                  const form = event.currentTarget.form;
                  if (form?.reportValidity() === true) {
                    void submit(personFrom(new FormData(form)), "resend");
                  }
                }}
              >
                {t.resend}
              </button>
            )}
            <Link to="/plataforma/crear" className="btn">
              {t.back}
            </Link>
          </div>
        </form>
      </section>
      <section className="card onboard-card narrow" aria-labelledby="community-summary">
        <h2 id="community-summary">{t.summaryTitle}</h2>
        <dl className="onboard-facts">
          <div>
            <dt>{t.factName}</dt>
            <dd>{community.name}</dd>
          </div>
          <div>
            <dt>{t.factNit}</dt>
            <dd>{community.nit}</dd>
          </div>
          <div>
            <dt>{t.factCity}</dt>
            <dd>{community.city}</dd>
          </div>
          <div>
            <dt>{t.factAddress}</dt>
            <dd>{community.address}</dd>
          </div>
        </dl>
        <p className="notice info">
          <StateShape shape="info" />
          <span>{t.summaryNote}</span>
        </p>
      </section>
    </div>
  );
}
