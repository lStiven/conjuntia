import { setSessionRenewal } from "../api/client";
import { refreshIdentityRefreshPost } from "../api/generated/identity/identity";
import { getAccessToken, getSessionGeneration, setAccessToken } from "./session";

/** The backend refuses a refresh or logout without this header (CSRF, see identity/CLAUDE.md). */
export const CSRF_HEADERS = { "X-Requested-With": "mi-conjunto" } as const;

let pending: Promise<boolean> | null = null;

/**
 * Whether there is a session. The access token lives in memory, so a reload loses it; the
 * refresh cookie then gets a new one. Fails closed: any answer but a new token, a rejection
 * or no connection included, means no session. Simultaneous callers share one request, so the
 * rotating refresh token is used once.
 */
export function restoreSession(): Promise<boolean> {
  if (getAccessToken() !== null) {
    return Promise.resolve(true);
  }
  pending ??= refresh().finally(() => {
    pending = null;
  });
  return pending;
}

async function refresh(): Promise<boolean> {
  const session = getSessionGeneration();
  try {
    const token = await refreshIdentityRefreshPost({ headers: CSRF_HEADERS });
    if (session !== getSessionGeneration()) {
      return false; // the person signed out or in meanwhile: this token is not theirs any more
    }
    setAccessToken(token.access_token);
    return true;
  } catch {
    // 401 (no session), 403 (refused) or no answer at all: nothing proves a session.
    return false;
  }
}

// Every request that answers 401 renews the session through here and is repeated once.
setSessionRenewal(restoreSession);
