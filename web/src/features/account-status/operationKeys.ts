/**
 * The `Idempotency-Key` of a CSV upload, remembered per community, operation and file content in
 * the browser's session storage (decided 2026-12-13, CodeRabbit on PR #50). If an upload is
 * applied but its answer is lost (the network drops, the page reloads, the person leaves and comes
 * back in the same tab), sending the same file again reuses the key, so the backend answers the
 * original receipt instead of opening the items twice or closing whatever matches by then
 * (`account_status/CLAUDE.md`, "Idempotency of the CSV files"). The key is forgotten as soon as an
 * answer arrives: after that, the same file picked again is a new operation, as before. It holds a
 * random key and a hash of the file, never the file, a token or personal data, and it ends with
 * the tab. Storage that is missing, blocked or full only loses the memory: each upload then gets a
 * fresh key, as it did before this.
 */
export type Operation = "open" | "close";

const KEY_FORMAT = /^[A-Za-z0-9_-]{1,64}$/;

async function fingerprint(file: Blob): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

const slotOf = (communityId: string, operation: Operation, hash: string) =>
  `mi-conjunto:csv-key:${communityId}:${operation}:${hash}`;

export interface OperationKey {
  readonly key: string;
  /** The backend answered: the next upload of this file is a new operation. */
  readonly forget: () => void;
}

/** The key this file was last sent with in this community and operation, or a new one. */
export async function operationKey(
  communityId: string,
  operation: Operation,
  file: Blob,
): Promise<OperationKey> {
  const slot = slotOf(communityId, operation, await fingerprint(file));
  let key: string | null = null;
  try {
    key = window.sessionStorage.getItem(slot);
  } catch {
    // Storage blocked: a fresh key, as if nothing was remembered.
  }
  if (key === null || !KEY_FORMAT.test(key)) {
    key = crypto.randomUUID();
    try {
      window.sessionStorage.setItem(slot, key);
    } catch {
      // Storage full or blocked: the upload works the same, it only cannot be recovered.
    }
  }
  return {
    key,
    forget: () => {
      try {
        window.sessionStorage.removeItem(slot);
      } catch {
        // Storage blocked: nothing was remembered, so nothing is left to forget.
      }
    },
  };
}
