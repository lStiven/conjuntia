import { Link, useLocation, useNavigate } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { useActivateInvitationIdentityInvitationsActivatePost } from "../../api/generated/identity/identity";
import { StateShape } from "../../components/shapes";
import { Landscape } from "../../components/landscape/Landscape";
import { SiteHeader } from "../../components/site-header/SiteHeader";
import { describeActivateError } from "./activateProblem";
import "./identity.css";
import { texts } from "./texts";

/** The invitation token, from the link's fragment (`/activate#token=...`); null when absent. */
function tokenFrom(hash: string): string | null {
  const token = new URLSearchParams(hash.replace(/^#/, "")).get("token");
  return token === null || token === "" ? null : token;
}

/**
 * Where an emailed invitation lands: the person chooses their password. The token travels in
 * the fragment so no server log or `Referer` sees it; this page keeps it in memory only and
 * takes it out of the address bar at once, so a screenshot, the history or a shared URL never
 * carries it. It does not sign the person in (the backend does not either).
 */
export function ActivatePage() {
  const navigate = useNavigate();
  const hash = useLocation({ select: (location) => location.hash });
  // Captured once: the fragment is cleaned below, and the token must outlive it.
  const [token] = useState(() => tokenFrom(hash));
  const [mismatch, setMismatch] = useState(false);
  // gcTime 0: the mutation, and the password it was called with, leave memory as soon as it ends.
  const { mutate, isPending, isSuccess, data, error } =
    useActivateInvitationIdentityInvitationsActivatePost({ mutation: { gcTime: 0 } });

  useEffect(() => {
    if (hash !== "") {
      void navigate({ to: ".", hash: "", replace: true });
    }
  }, [hash, navigate]);

  const problem = error === null ? null : describeActivateError(error);
  const deadLink = token === null || problem?.linkDead === true;

  return (
    <>
      <Landscape />
      <SiteHeader showSignIn />
      <main className="auth">
        {isSuccess ? (
          <section className="card auth-card" aria-live="polite">
            <h1>{texts.activate.title}</h1>
            <p className="notice info">
              <StateShape shape="ok" />
              <span>{texts.activate.done(data.full_name.split(" ")[0] ?? data.full_name)}</span>
            </p>
            <Link to="/ingresar" className="btn main">
              {texts.activate.signIn}
            </Link>
          </section>
        ) : (
          <form
            className="card auth-card"
            onSubmit={(event) => {
              event.preventDefault();
              const form = new FormData(event.currentTarget);
              const password = form.get("password");
              const confirm = form.get("confirm");
              if (token === null || typeof password !== "string" || typeof confirm !== "string") {
                return;
              }
              if (password !== confirm) {
                setMismatch(true);
                return;
              }
              setMismatch(false);
              mutate({ data: { token, password } });
            }}
          >
            <h1>{texts.activate.title}</h1>
            {token === null && (
              <p className="notice warn" role="alert">
                <StateShape shape="warn" />
                <span>{texts.activate.missingToken}</span>
              </p>
            )}
            {problem !== null && (
              <p className="notice bad" role="alert">
                <StateShape shape="bad" />
                <span>{problem.message}</span>
              </p>
            )}
            {mismatch && (
              <p className="notice bad" role="alert">
                <StateShape shape="bad" />
                <span>{texts.activate.mismatch}</span>
              </p>
            )}
            {problem?.signInInstead === true && (
              <Link to="/ingresar" className="btn main">
                {texts.activate.signIn}
              </Link>
            )}
            {!deadLink && problem?.signInInstead !== true && (
              <>
                <p className="auth-aside">{texts.activate.intro}</p>
                <label className="field">
                  {texts.activate.password}
                  <input
                    type="password"
                    name="password"
                    autoComplete="new-password"
                    minLength={12}
                    maxLength={128}
                    required
                  />
                </label>
                <label className="field">
                  {texts.activate.confirm}
                  <input
                    type="password"
                    name="confirm"
                    autoComplete="new-password"
                    maxLength={128}
                    required
                  />
                </label>
                <button
                  type="submit"
                  className="btn main"
                  disabled={isPending}
                  aria-busy={isPending}
                >
                  {isPending ? texts.activate.submitting : texts.activate.submit}
                </button>
              </>
            )}
          </form>
        )}
      </main>
    </>
  );
}
