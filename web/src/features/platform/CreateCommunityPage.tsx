import { Link, useNavigate } from "@tanstack/react-router";
import { useRegisterCommunityCommunitiesPost } from "../../api/generated/communities/communities";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { StateShape } from "../../components/shapes";
import { describeCommunityError } from "./onboardingProblem";
import { OnboardingSteps, ProblemNotice } from "./OnboardingParts";
import "./platform.css";
import { texts } from "./texts";

const t = texts.create;

/** Reads a required text field of the submitted form; the inputs are `required`, so it is there. */
function field(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value.trim() : "";
}

/**
 * Screen 1.0, step 1 (approved Fase 1 mockup): the platform registers a community. The NIT's
 * format and check digit are the backend's rule; its 409 and 422 are shown in Spanish. On success
 * the person goes on to name the first administrator, at the community's own address.
 */
export function CreateCommunityPage() {
  const navigate = useNavigate();
  const heading = usePageHeading(t.title);
  const register = useRegisterCommunityCommunitiesPost({
    mutation: {
      onSuccess: (community) =>
        navigate({
          to: "/plataforma/crear/$communityId",
          params: { communityId: community.id },
        }),
    },
  });
  const problem = register.error === null ? null : describeCommunityError(register.error);

  return (
    <div className="onboard">
      <header className="onboard-head">
        <h1 ref={heading} tabIndex={-1}>
          {t.title}
        </h1>
        <p>{t.intro}</p>
      </header>
      <OnboardingSteps current={1} />
      <div className="onboard-grid">
        <section className="card onboard-card wide" aria-labelledby="community-form">
          <h2 id="community-form">{t.formTitle}</h2>
          <form
            className="onboard-form"
            onSubmit={(event) => {
              event.preventDefault();
              const form = new FormData(event.currentTarget);
              register.mutate({
                data: {
                  name: field(form, "name"),
                  nit: field(form, "nit"),
                  city: field(form, "city"),
                  address: field(form, "address"),
                },
              });
            }}
          >
            {problem !== null && <ProblemNotice problem={problem} />}
            <label className="field">
              {t.name}
              <input name="name" autoComplete="organization" required />
            </label>
            <div className="onboard-pair">
              <div className="onboard-field">
                <label className="field">
                  {t.nit}
                  <input name="nit" required aria-describedby="nit-hint" />
                </label>
                <span id="nit-hint" className="hint">
                  {t.nitHint}
                </span>
              </div>
              <label className="field">
                {t.city}
                <input name="city" autoComplete="address-level2" required />
              </label>
            </div>
            <label className="field">
              {t.address}
              <input name="address" autoComplete="street-address" required />
            </label>
            <div className="onboard-actions">
              <button
                type="submit"
                className="btn main"
                disabled={register.isPending}
                aria-busy={register.isPending}
              >
                {register.isPending ? t.submitting : t.submit}
              </button>
              <Link to="/plataforma" className="btn">
                {t.cancel}
              </Link>
            </div>
          </form>
        </section>
        <section className="card onboard-card narrow" aria-labelledby="community-next">
          <h2 id="community-next">{t.nextTitle}</h2>
          <ul className="onboard-rows">
            <li>
              <strong>{t.nextUnits}</strong>
              <span className="muted">{t.nextUnitsText}</span>
            </li>
            <li>
              <strong>{t.nextAdmin}</strong>
              <span className="muted">{t.nextAdminText}</span>
            </li>
          </ul>
          <p className="notice info">
            <StateShape shape="info" />
            <span>{t.nextNit}</span>
          </p>
        </section>
      </div>
    </div>
  );
}
