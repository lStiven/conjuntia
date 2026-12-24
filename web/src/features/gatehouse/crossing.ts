import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  getGateMovementsCommunitiesCommunityIdGatesGateIdMovementsGetQueryKey,
  getListGatesCommunitiesCommunityIdGatesGetQueryKey,
  recordExitCommunitiesCommunityIdGateExitsPost,
  validateEntryCommunitiesCommunityIdGateEntriesPost,
} from "../../api/generated/gatehouse/gatehouse";
import {
  Refusal,
  type EntryRequest,
  type ExitRequest,
  type GateResponse,
} from "../../api/generated/model";
import { ApiError, NetworkError } from "../../api/client";
import { texts } from "./texts";

export type Direction = "in" | "out";

/** One person crossing the gate, ready to send. `who` is what the receipt says of them. */
export type Crossing =
  | { readonly direction: "in"; readonly body: EntryRequest; readonly who: string | null }
  | { readonly direction: "out"; readonly body: ExitRequest; readonly who: string | null };

/** What the backend confirmed. */
export interface Receipt {
  readonly direction: Direction;
  readonly tower: string;
  readonly number: string;
  readonly who: string | null;
  readonly at: string;
}

export const DOCUMENT = /^[A-Za-z0-9]{4,20}$/;

async function register(communityId: string, crossing: Crossing): Promise<Receipt> {
  const { direction, who } = crossing;
  if (direction === "in") {
    const entry = await validateEntryCommunitiesCommunityIdGateEntriesPost(
      communityId,
      crossing.body,
    );
    const { tower, number, visitor_name: visitor } = entry;
    return { direction, tower, number, who: visitor ?? who, at: new Date().toISOString() };
  }
  const { tower, number } = await recordExitCommunitiesCommunityIdGateExitsPost(
    communityId,
    crossing.body,
  );
  return { direction, tower, number, who, at: new Date().toISOString() };
}

/**
 * Registers an entry or an exit. What it sends holds a credential or a document, so the
 * mutation is dropped from the cache as soon as nothing shows it (`gcTime: 0`).
 */
export function useCrossing(communityId: string, gate: GateResponse) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (crossing: Crossing) => register(communityId, crossing),
    gcTime: 0,
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: getGateMovementsCommunitiesCommunityIdGatesGateIdMovementsGetQueryKey(
          communityId,
          gate.id,
        ),
      });
    },
    onError: (error) => {
      if (error instanceof ApiError && error.status === 404) {
        // It may be the gate that is gone, not the code.
        void queryClient.invalidateQueries({
          queryKey: getListGatesCommunitiesCommunityIdGatesGetQueryKey(communityId),
        });
      }
    },
  });
}

/** Why a crossing was not registered. */
export type Failure =
  | { readonly kind: "refused"; readonly reason: Refusal }
  | { readonly kind: "not-found" | "rejected" }
  | { readonly kind: "session" | "forbidden" | "offline" | "server" };

const REASONS: ReadonlySet<unknown> = new Set(Object.values(Refusal));
const isReason = (value: unknown): value is Refusal => REASONS.has(value);

function reasonOf(body: unknown): Refusal | null {
  if (typeof body !== "object" || body === null || !("detail" in body)) {
    return null;
  }
  const { detail } = body;
  if (typeof detail !== "object" || detail === null || !("reason" in detail)) {
    return null;
  }
  return isReason(detail.reason) ? detail.reason : null;
}

const BY_STATUS: Readonly<Record<number, Failure>> = {
  401: { kind: "session" },
  403: { kind: "forbidden" },
  404: { kind: "not-found" },
  422: { kind: "rejected" },
};

export function failureOf(error: unknown): Failure {
  if (error instanceof NetworkError) {
    return { kind: "offline" };
  }
  if (!(error instanceof ApiError)) {
    return { kind: "server" };
  }
  const reason = error.status === 409 ? reasonOf(error.body) : null;
  return reason === null
    ? (BY_STATUS[error.status] ?? { kind: "server" })
    : { kind: "refused", reason };
}

/** What is said of a failure that is not about the data: a title and what to do. */
export function commonWords(kind: "session" | "forbidden" | "offline" | "server") {
  return texts.refused[kind];
}
