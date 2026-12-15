/**
 * The last community entered on this device (design roadmap 2.2), so the picker can offer
 * "Entrar al último conjunto". It is a device preference like the appearance: an id, never a
 * token or anything of the account. The picker shows it only when it is one of the signed-in
 * person's own communities, so on a shared device nobody learns where the previous person went.
 * Storage can be missing or full: every access is wrapped and fails quietly.
 */
const KEY = "mi-conjunto.last-community";

export function lastCommunity(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function rememberCommunity(communityId: string): void {
  try {
    localStorage.setItem(KEY, communityId);
  } catch {
    // Not remembered; the picker still lists every community.
  }
}

/** Forgets it only if it is still this one (a 404: no longer a member, or no such community). */
export function forgetCommunity(communityId: string): void {
  try {
    if (localStorage.getItem(KEY) === communityId) {
      localStorage.removeItem(KEY);
    }
  } catch {
    // Nothing to forget.
  }
}
