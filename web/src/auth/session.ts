import { useSyncExternalStore } from "react";

/**
 * The access token lives in memory only (approved 2026-11-22): never in localStorage,
 * sessionStorage or IndexedDB, so an injected script cannot read it from storage. A page
 * reload loses it; the refresh cookie (M7) will restore the session.
 */
let accessToken: string | null = null;
const listeners = new Set<() => void>();

export function getAccessToken(): string | null {
  return accessToken;
}

export function setAccessToken(token: string | null): void {
  accessToken = token;
  for (const listener of listeners) {
    listener();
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
