import { getAccessToken, getSessionGeneration, subscribe } from "../../auth/session";

/**
 * Resolves once there is an access token, the session changes (a sign-out or sign-in) or
 * `deadline` (a `Date.now()` instant) passes, whichever comes first. A null token with the same
 * session means another request is renewing it, or the renewal failed. A CSV upload is never
 * sent without a token, because `apiFetch` cannot tell whose session a request sent with none
 * belonged to when it renews it; the caller checks the token again after this resolves.
 */
export function tokenSettled(session: number, deadline: number): Promise<void> {
  const settled = () => getAccessToken() !== null || getSessionGeneration() !== session;
  if (settled()) {
    return Promise.resolve();
  }
  return new Promise((resolve) => {
    const done = () => {
      clearTimeout(timer);
      stop();
      resolve();
    };
    const timer = setTimeout(done, Math.max(0, deadline - Date.now()));
    const stop = subscribe(() => {
      if (settled()) {
        done();
      }
    });
  });
}
