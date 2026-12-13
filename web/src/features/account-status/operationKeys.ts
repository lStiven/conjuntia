/**
 * The `Idempotency-Key` of a CSV upload, remembered per account, community, operation and file
 * content in the browser's session storage (decided 2026-12-13, CodeRabbit on PR #50). If an
 * upload may have been applied but its answer did not say so (the network drops, the page reloads,
 * the first request is still running), sending the same file again reuses the key, so the backend
 * answers the original receipt instead of opening the items twice or closing whatever matches by
 * then (`account_status/CLAUDE.md`, "Idempotency of the CSV files"). The key is forgotten only when
 * an answer settles the operation (`sendWithKey` decides which). Slots are per account, so a
 * person who signs in after another in the same tab never reuses their key or sees their receipt.
 * It holds a random key, the account id the token names and a hash of the file, never the file, a
 * token or personal data, and it ends with the tab. Storage that is missing, blocked or full only
 * loses the memory: each upload then gets a fresh key.
 */
export type Operation = "open" | "close";

const KEY_FORMAT = /^[A-Za-z0-9_-]{1,64}$/;

async function fingerprint(file: Blob): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

const slotOf = (account: string, communityId: string, operation: Operation, hash: string) =>
  `mi-conjunto:csv-key:${account}:${communityId}:${operation}:${hash}`;

export interface OperationKey {
  readonly key: string;
  /**
   * The operation is settled: the next upload of this file is a new one. Removes the slot only
   * while it still holds this key and no later send took it (the screen reopened while this one
   * was in flight and sent the file again): that later send's retry must still replay.
   */
  readonly forget: () => void;
}

/**
 * How many sends took each slot in this tab. Memory is enough: a reload aborts every request in
 * flight, so no answer of an earlier page can arrive to forget anything.
 */
const sends = new Map<string, number>();

function readSlot(slot: string): string | null {
  try {
    return window.sessionStorage.getItem(slot);
  } catch {
    return null; // Storage blocked: as if nothing was remembered.
  }
}

/** A file whose slot is known: `take` gives its key, at the moment the request leaves. */
export interface PreparedKey {
  readonly take: () => OperationKey;
}

/** The key this slot holds, or a new one stored there; counts this send as the slot's latest. */
function take(slot: string): OperationKey {
  const mine = (sends.get(slot) ?? 0) + 1;
  sends.set(slot, mine);
  const stored = readSlot(slot);
  const key = stored !== null && KEY_FORMAT.test(stored) ? stored : crypto.randomUUID();
  if (key !== stored) {
    try {
      window.sessionStorage.setItem(slot, key);
    } catch {
      // Storage full or blocked: the upload works the same, it only cannot be recovered.
    }
  }
  return {
    key,
    forget: () => {
      if (readSlot(slot) !== key || sends.get(slot) !== mine) {
        return; // A newer operation holds the slot, a later send took the key, or nothing does.
      }
      try {
        window.sessionStorage.removeItem(slot);
      } catch {
        // Storage blocked: nothing was remembered, so nothing is left to forget.
      }
    },
  };
}

/**
 * Hashes the file to find its slot for this account, community and operation. The key is taken
 * later, with no `await` before the request leaves, so a send that never leaves (the session
 * changed meanwhile) takes nothing. With no account (a token that cannot be read) the key is
 * never remembered.
 */
export async function prepareKey(
  account: string | null,
  communityId: string,
  operation: Operation,
  file: Blob,
): Promise<PreparedKey> {
  if (account === null) {
    return { take: () => ({ key: crypto.randomUUID(), forget: () => undefined }) };
  }
  const slot = slotOf(account, communityId, operation, await fingerprint(file));
  return { take: () => take(slot) };
}
