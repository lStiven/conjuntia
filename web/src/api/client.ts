import { getAccessToken } from "../auth/session";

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

/**
 * The fetcher behind every generated function (orval's mutator). It prefixes the API base
 * URL and adds the in-memory session token. A 2xx resolves to the parsed body; any other
 * status throws an `ApiError`, so TanStack Query sees it as an error (no `onSuccess`, no
 * cached data) and the screen shows the backend's answer.
 */
export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getAccessToken();
  if (token !== null) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const response = await network(
    () => fetch(`${API_BASE_URL}${path}`, { ...init, headers }),
    init.signal,
  );
  const text = await network(() => response.text(), init.signal);
  const body = parse(text, response.headers.get("Content-Type"));
  if (!response.ok) {
    throw new ApiError(response.status, body, response.headers);
  }
  // oxlint-disable-next-line typescript/no-unsafe-type-assertion -- T is the 2xx body the contract declares for this endpoint (openapi.json, checked by a backend test); it is not validated at runtime.
  return body as T;
}
