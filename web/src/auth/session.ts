import { useSyncExternalStore } from "react";

/**
 * The access token lives in memory only (approved 2026-11-22): never in localStorage,
 * sessionStorage or IndexedDB, so an injected script cannot read it from storage. A page
 * reload loses it; the refresh cookie (M7) will restore the session.
 */
let accessToken: string | null = null;
let generation = 0;
const listeners = new Set<() => void>();

/**
 * Which session is current: it changes when a person signs in or out, never when a token is
 * only renewed. A renewal or a repeated request that started in an earlier session must not
 * touch this one (a refresh still in flight must not bring a signed-out person's token back).
 */
export function getSessionGeneration(): number {
  return generation;
}

/** Signs in (a token) or out (null): a new session, so anything still in flight is stale. */
export function replaceSession(token: string | null): void {
  generation += 1;
  setAccessToken(token);
}

export function getAccessToken(): string | null {
  return accessToken;
}

export function setAccessToken(token: string | null): void {
  accessToken = token;
  for (const listener of listeners) {
    listener();
  }
}

/**
 * The account a token was issued to: the `sub` claim of its payload. Read only to compare two
 * tokens of this browser, never to trust one (the backend verifies every token on every request).
 * Null for anything that is not a JWT with a text `sub`.
 */
export function accountOf(token: string | null): string | null {
  const payload = token?.split(".")[1];
  if (payload === undefined) {
    return null;
  }
  try {
    const bytes = Uint8Array.from(atob(payload.replaceAll("-", "+").replaceAll("_", "/")), (c) =>
      c.charCodeAt(0),
    );
    const claims: unknown = JSON.parse(new TextDecoder().decode(bytes));
    return typeof claims === "object" &&
      claims !== null &&
      "sub" in claims &&
      typeof claims.sub === "string"
      ? claims.sub
      : null;
  } catch {
    return null;
  }
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useAccessToken(): string | null {
  return useSyncExternalStore(subscribe, getAccessToken);
}
