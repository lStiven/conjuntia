import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { useLoginIdentityTokenPost } from "../../api/generated/identity/identity";
import { replaceSession } from "../../auth/session";
import { StateShape } from "../../components/shapes";
import { Landscape } from "../../components/landscape/Landscape";
import { SiteHeader } from "../../components/site-header/SiteHeader";
import "./identity.css";
import { chooseLanding } from "./landing";
import { describeLoginError } from "./loginProblem";
import { texts } from "./texts";

/** The sign-in page. The backend decides; this page only says what it answered. */
export function LoginPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  // gcTime 0: the mutation, and the password it was called with, leave memory as soon as it ends.
  const { mutate, reset, isPending, error } = useLoginIdentityTokenPost({
    mutation: { gcTime: 0 },
  });
  // The moment the backend lets this person try again (429), as a time in milliseconds.
  const [blockedUntil, setBlockedUntil] = useState<number | null>(null);
  // Showing the password is a choice of this moment only: it never outlives the page.
  const [showPassword, setShowPassword] = useState(false);

  useEffect(() => {
    if (blockedUntil === null) {
      return undefined;
    }
    const timer = setTimeout(
      () => {
        setBlockedUntil(null);
        reset();
      },
      Math.max(0, blockedUntil - Date.now()),
    );
    return () => {
      clearTimeout(timer);
    };
  }, [blockedUntil, reset]);

  const problem = error === null ? null : describeLoginError(error);

  return (
    <>
      <Landscape />
      <SiteHeader />
      <main className="auth">
        <form
          className="card auth-card"
          onSubmit={(event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            const email = form.get("email");
            const password = form.get("password");
            if (typeof email !== "string" || typeof password !== "string") {
              return;
            }
            mutate(
              { data: { email: email.trim(), password } },
              {
                onSuccess: (token) => {
                  // Nothing cached by a previous session may be shown to this one.
                  queryClient.clear();
                  replaceSession(token.access_token);
                  void chooseLanding().then((landing) =>
                    landing.to === "/c/$communityId"
                      ? navigate({ to: landing.to, params: { communityId: landing.communityId } })
                      : navigate({ to: landing.to }),
                  );
                },
                onError: (failure) => {
                  const { waitSeconds } = describeLoginError(failure);
                  if (waitSeconds !== null) {
                    setBlockedUntil(Date.now() + waitSeconds * 1000);
                  }
                },
              },
            );
          }}
        >
          <h1>{texts.login.title}</h1>
          {problem !== null && (
            <p className={`notice ${problem.tone}`} role="alert">
              <StateShape shape={problem.tone === "bad" ? "bad" : "warn"} />
              <span>{problem.message}</span>
            </p>
          )}
          <label className="field">
            {texts.login.email}
            <input
              type="email"
              name="email"
              autoComplete="username"
              placeholder={texts.login.emailPlaceholder}
              required
            />
          </label>
          <div className="field">
            <label htmlFor="login-password">{texts.login.password}</label>
            <div className="password-input">
              <input
                id="login-password"
                type={showPassword ? "text" : "password"}
                name="password"
                autoComplete="current-password"
                aria-describedby="login-password-help"
                required
              />
              <button
                type="button"
                className="btn password-toggle"
                aria-pressed={showPassword}
                onClick={() => {
                  setShowPassword((shown) => !shown);
                }}
              >
                {showPassword ? texts.login.hidePassword : texts.login.showPassword}
              </button>
            </div>
            <p id="login-password-help" className="field-hint">
              {texts.login.forgotten}
            </p>
          </div>
          <button
            type="submit"
            className="btn main"
            disabled={isPending || blockedUntil !== null}
            aria-busy={isPending}
          >
            {isPending ? texts.login.submitting : texts.login.submit}
          </button>
          <p className="auth-aside">{texts.login.invited}</p>
        </form>
      </main>
    </>
  );
}
