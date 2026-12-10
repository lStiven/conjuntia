import { accountOf, getAccessToken, getSessionGeneration, setAccessToken } from "../auth/session";

/** Same origin: the Vite proxy (development) and the host (production) route /api to FastAPI. */
export const API_BASE_URL = "/api";

/**
 * The backend answered with an error status. `body` is one of the error bodies the contract
 * declares for the endpoint (`E`), or, for an answer it does not declare (a proxy's 502, an
 * unexpected 500), the raw text or null. `headers` keeps answers such as `Retry-After`.
 */
export class ApiError<E = unknown> extends Error {
  readonly status: number;
  readonly body: E | string | null;
  readonly headers: Headers;

  constructor(status: number, body: E | string | null, headers: Headers) {
    super(`The API answered ${String(status)}`);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
    this.headers = headers;
  }
}

/** The request never got a complete answer: offline, DNS, refused or dropped connection. */
export class NetworkError extends Error {
  constructor(cause: unknown) {
    super("The API could not be reached", { cause });
    this.name = "NetworkError";
  }
}

/**
 * What a generated query or mutation fails with (orval reads this export): `E` is the union
 * of the error bodies the contract declares for that endpoint.
 */
export type ErrorType<E> = ApiError<E> | NetworkError;

/** Runs a network step; a failure is a NetworkError unless the request was cancelled. */
async function network<T>(step: () => Promise<T>, signal: RequestInit["signal"]): Promise<T> {
  try {
    return await step();
  } catch (error) {
    // A cancelled request is TanStack Query's business, not a network failure. The signal
    // says so in every realm; the error's class does not (DOMException differs per realm).
    if (signal?.aborted === true) {
      throw error;
    }
    throw new NetworkError(error);
  }
}

/** JSON, the raw text when it is not JSON, or null when it is empty. */
function parse(text: string, contentType: string | null): unknown {
  if (text === "") {
    return null;
  }
  if (contentType?.includes("json") !== true) {
    return text;
  }
  try {
    return JSON.parse(text);
  } catch {
    return text; // announced as JSON but malformed or cut short: keep what arrived
  }
}

/** Asks for a new access token with the refresh cookie; true when there is one now. */
type SessionRenewal = () => Promise<boolean>;

let renewSession: SessionRenewal | null = null;

/**
 * Registers how an expired access token is renewed (`restoreSession`). It is injected, not
 * imported: the renewal calls the generated client, which calls this module.
 */
export function setSessionRenewal(renewal: SessionRenewal | null): void {
  renewSession = renewal;
}

/**
 * A 401 on these paths is their own answer, not an expired token: wrong credentials, no
 * refresh cookie, a bad invitation. Renewing and retrying would repeat it or loop.
 */
const NO_RENEWAL = [
  "/identity/token",
  "/identity/refresh",
  "/identity/logout",
  "/identity/invitations/activate",
] as const;

function renewable(path: string, init: RequestInit): boolean {
  return (
    renewSession !== null &&
    init.signal?.aborted !== true &&
    !NO_RENEWAL.some((prefix) => path === prefix || path.startsWith(`${prefix}?`))
  );
}

/** One request with the token it is given; returns the answer, whatever its status. */
async function send(
  path: string,
  init: RequestInit,
  token: string | null,
): Promise<{ response: Response; body: unknown }> {
  const headers = new Headers(init.headers);
  if (token !== null) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const response = await network(
    () => fetch(`${API_BASE_URL}${path}`, { ...init, headers }),
    init.signal,
  );
  const text = await network(() => response.text(), init.signal);
  return { response, body: parse(text, response.headers.get("Content-Type")) };
}

/**
 * A new token for the request that was refused with `sent`. Another request may have renewed
 * already (then its token is used); otherwise the refused one is dropped and the renewal is
 * asked for. Simultaneous callers share one renewal, because the refresh token rotates.
 */
async function renewedToken(sent: string | null): Promise<string | null> {
  const current = getAccessToken();
  if (current !== null && current !== sent) {
    return sameAccount(sent, current) ? current : endSessionOfAnotherAccount();
  }
  setAccessToken(null);
  const renewed = (await renewSession?.()) === true ? getAccessToken() : null;
  return sameAccount(sent, renewed) ? renewed : endSessionOfAnotherAccount();
}

/**
 * Whether a renewed token belongs to whoever sent the refused one. The refresh cookie is shared
 * by every tab: if another person signed in from another tab, repeating this request would
 * carry out, as them, something this person started. Tokens that cannot be read (null on
 * either side, as after a reload) are not compared.
 */
function sameAccount(sent: string | null, renewed: string | null): boolean {
  const before = accountOf(sent);
  const after = accountOf(renewed);
  return before === null || after === null || before === after;
}

/** The cookie belongs to someone else now: this tab's session is over, the original 401 stands. */
function endSessionOfAnotherAccount(): null {
  setAccessToken(null);
  return null;
}

/**
 * The fetcher behind every generated function (orval's mutator). It prefixes the API base
 * URL and adds the in-memory session token. A 2xx resolves to the parsed body; any other
 * status throws an `ApiError`, so TanStack Query sees it as an error (no `onSuccess`, no
 * cached data) and the screen shows the backend's answer. The access token lasts 15
 * minutes: a 401 renews it with the refresh cookie and repeats the request once, so only a
 * session that is really over reaches the screen as a 401.
 */
export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const sent = getAccessToken();
  const session = getSessionGeneration();
  let { response, body } = await send(path, init, sent);
  // Another person signing in or out while this waited: never repeat it as the next session.
  if (response.status === 401 && renewable(path, init) && session === getSessionGeneration()) {
    const token = await renewedToken(sent);
    if (token !== null && session === getSessionGeneration()) {
      ({ response, body } = await send(path, init, token));
    }
  }
  if (!response.ok) {
    throw new ApiError(response.status, body, response.headers);
  }
  // oxlint-disable-next-line typescript/no-unsafe-type-assertion -- T is the 2xx body the contract declares for this endpoint (openapi.json, checked by a backend test); it is not validated at runtime.
  return body as T;
}
