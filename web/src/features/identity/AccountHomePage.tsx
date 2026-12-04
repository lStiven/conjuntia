import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { useEffect } from "react";
import { ApiError } from "../../api/client";
import {
  useLogoutIdentityLogoutPost,
  useMeIdentityMeGet,
} from "../../api/generated/identity/identity";
import { CSRF_HEADERS, restoreSession } from "../../auth/restore";
import { setAccessToken } from "../../auth/session";
import { StateShape } from "../../components/shapes";
import { SiteHeader } from "../../components/site-header/SiteHeader";
import "./identity.css";
import { texts } from "./texts";

/**
 * Where a person lands after signing in, until the community screens exist (they come with the
 * residents module). It shows who the session belongs to and ends it.
 */
export function AccountHomePage() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { data, error, isPending, isError, isSuccess, refetch } = useMeIdentityMeGet();
  const logout = useLogoutIdentityLogoutPost({ request: { headers: CSRF_HEADERS } });
  const renew = useMutation({ mutationFn: restoreSession });

  // The access token lasts 15 minutes. A 401 does not mean the session ended: the refresh cookie
  // may still be good. Try it once; only if that fails too is the session really over. Saying
  // "ended" while the cookie lives would leave the next person on this device signed in.
  const unauthorized = error instanceof ApiError && error.status === 401;
  const { mutate: tryRenew, reset: resetRenew, isIdle: renewIdle, data: renewed } = renew;
  useEffect(() => {
    if (unauthorized && renewIdle) {
      // restoreSession keeps a token it has: drop the one that was refused so it asks for a new one.
      setAccessToken(null);
      tryRenew(undefined, {
        onSuccess: (restored) => {
          if (restored) {
            void refetch();
          }
        },
      });
    } else if (!unauthorized && !renewIdle) {
      // The account loaded again: the next 401 (15 minutes later) may renew once more.
      resetRenew();
    }
  }, [unauthorized, renewIdle, tryRenew, resetRenew, refetch]);

  const sessionEnded = unauthorized && renewed === false;
  const renewing = unauthorized && !sessionEnded;

  const signOut = (
    <>
      {logout.isError && (
        <p className="notice warn" role="alert">
          <StateShape shape="warn" />
          <span>{texts.account.signOutFailed}</span>
        </p>
      )}
      <button
        type="button"
        className="btn"
        disabled={logout.isPending}
        onClick={() => {
          logout.mutate(undefined, {
            onSuccess: () => {
              setAccessToken(null);
              queryClient.clear();
              void navigate({ to: "/" });
            },
          });
        }}
      >
        {logout.isPending ? texts.account.signingOut : texts.account.signOut}
      </button>
    </>
  );

  return (
    <>
      <SiteHeader />
      <main className="auth">
        <section className="card auth-card" aria-live="polite">
          {(isPending || renewing) && <output>{texts.account.loading}</output>}
          {sessionEnded && (
            <>
              <p className="notice warn">
                <StateShape shape="warn" />
                <span>{texts.account.sessionEnded}</span>
              </p>
              <Link to="/ingresar" className="btn main">
                {texts.account.signIn}
              </Link>
            </>
          )}
          {isError && !unauthorized && (
            <>
              <p className="notice warn" role="alert">
                <StateShape shape="warn" />
                <span>{texts.account.loadFailed}</span>
              </p>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  void refetch();
                }}
              >
                {texts.account.retry}
              </button>
              {signOut}
            </>
          )}
          {isSuccess && (
            <>
              <h1>{texts.account.greeting(data.full_name.split(" ")[0] ?? data.full_name)}</h1>
              <p className="auth-aside">{data.email}</p>
              {data.is_platform_administrator && (
                <p className="state-tag ok">
                  <StateShape shape="ok" />
                  {texts.account.platformAdministrator}
                </p>
              )}
              <p className="notice info">
                <StateShape shape="info" />
                <span>{texts.account.nextSteps}</span>
              </p>
              {signOut}
            </>
          )}
        </section>
      </main>
    </>
  );
}
