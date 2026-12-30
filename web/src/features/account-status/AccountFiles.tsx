import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError } from "../../api/client";
import {
  closeItemsCommunitiesCommunityIdAccountStatusItemsClosePost,
  openItemsCommunitiesCommunityIdAccountStatusItemsPost,
} from "../../api/generated/account-status/account-status";
import type { UnitResponse } from "../../api/generated/model";
import { accountOf, getAccessToken, getSessionGeneration } from "../../auth/session";
import { CsvCard } from "../../components/csv-card/CsvCard";
import type { CsvTask } from "../../components/csv-card/task";
import { bogotaDay } from "../people";
import {
  CLOSE_COLUMNS,
  closeTemplate,
  OPEN_COLUMNS,
  openTemplate,
  reviewClose,
  reviewOpen,
  unitOnLine,
} from "./itemsCsv";
import { prepareKey, type Operation } from "./operationKeys";
import { describeError, SessionChanged } from "./problem";
import { texts } from "./texts";
import { tokenSettled } from "./tokenSettled";

const t = texts.files;

/** A batch changed items of any unit: every list of items on screen is read again. */
async function refreshItems(queryClient: ReturnType<typeof useQueryClient>, communityId: string) {
  const prefix = `/communities/${communityId}/account-status/`;
  await queryClient.invalidateQueries({
    predicate: (query) => {
      const [key] = query.queryKey;
      return typeof key === "string" && key.startsWith(prefix);
    },
  });
}

/** The longest an upload waits, in all, for a renewal another request started. */
const RENEWAL_WAIT_MS = 10_000;

/**
 * The answers that refuse the file itself: the backend records nothing for them (the file is read
 * and checked before its key is looked up), so the key is free for the corrected file.
 */
const FILE_REFUSED = new Set([400, 413, 415, 422]);

/**
 * Sends a CSV with the key this file was last sent with (`operationKeys.ts`), so a retry replays
 * the original receipt. The key is let go only when the answer settles the operation: a success,
 * or a refusal of the file itself. Every other answer keeps it, because it says nothing about an
 * earlier attempt that may have been applied: a network failure, a 5xx, a 409 (the first request
 * is still running, or the key was used for another file), a 401 or 403 on a retry. The account
 * and session are read before the file is hashed and checked again right before the request
 * leaves; the key is taken and the request started with no `await` in between (`apiFetch` reads
 * the token as it starts), so an upload started by one person never goes out as the next one,
 * and one that does not go out takes no key. A token another request is renewing is waited
 * for, `RENEWAL_WAIT_MS` in all.
 */
async function sendWithKey<T>(
  communityId: string,
  operation: Operation,
  file: File,
  send: (headers: { "Idempotency-Key": string }) => Promise<T>,
): Promise<T> {
  const session = getSessionGeneration();
  const deadline = Date.now() + RENEWAL_WAIT_MS;
  await tokenSettled(session, deadline);
  const before = getAccessToken();
  if (before === null || session !== getSessionGeneration()) {
    throw new SessionChanged(); // no renewal came, or someone signed out or in
  }
  const account = accountOf(before);
  const prepared = await prepareKey(account, communityId, operation, file);
  await tokenSettled(session, deadline);
  const token = getAccessToken();
  if (token === null || session !== getSessionGeneration() || account !== accountOf(token)) {
    // No renewal came, someone signed out or in meanwhile, or the token now names a different
    // account than the one read before hashing (an unreadable one turning readable counts too).
    throw new SessionChanged();
  }
  const { key, forget } = prepared.take();
  try {
    const answer = await send({ "Idempotency-Key": key });
    forget();
    return answer;
  } catch (error) {
    if (error instanceof ApiError && FILE_REFUSED.has(error.status)) {
      forget();
    }
    throw error;
  }
}

const todayInBogota = () => bogotaDay(new Date());

function useOpen(communityId: string, units: readonly UnitResponse[]): CsvTask {
  // The backend takes the day the file arrives, so it is read again with each file.
  const [today, setToday] = useState(todayInBogota);
  const queryClient = useQueryClient();
  const send = useMutation({
    mutationFn: (file: File) =>
      sendWithKey(communityId, "open", file, (headers) =>
        openItemsCommunitiesCommunityIdAccountStatusItemsPost(communityId, file, { headers }),
      ),
    onSuccess: () => refreshItems(queryClient, communityId),
  });
  const answer = send.data;
  return {
    id: "open",
    label: t.open.label,
    help: t.open.help,
    columns: OPEN_COLUMNS,
    template: { label: t.template, fileName: t.open.templateFile, rows: openTemplate(today) },
    review: reviewOpen(units, today),
    nothingDone: t.open.nothing,
    send: send.mutate,
    pending: send.isPending,
    problem: send.isError ? describeError(send.error, "file") : null,
    done:
      answer === undefined
        ? null
        : () => ({
            title: t.open.done(answer.items_opened),
            detail: t.open.doneMore(answer.items_opened),
          }),
    reset: () => {
      send.reset();
      setToday(todayInBogota());
    },
  };
}

function useClose(communityId: string, units: readonly UnitResponse[]): CsvTask {
  const queryClient = useQueryClient();
  const send = useMutation({
    mutationFn: (file: File) =>
      sendWithKey(communityId, "close", file, (headers) =>
        closeItemsCommunitiesCommunityIdAccountStatusItemsClosePost(communityId, file, { headers }),
      ),
    onSuccess: () => refreshItems(queryClient, communityId),
  });
  const answer = send.data;
  return {
    id: "close",
    label: t.close.label,
    help: t.close.help,
    columns: CLOSE_COLUMNS,
    template: { label: t.template, fileName: t.close.templateFile, rows: closeTemplate() },
    review: reviewClose(units),
    nothingDone: t.close.nothing,
    send: send.mutate,
    pending: send.isPending,
    problem: send.isError ? describeError(send.error, "file") : null,
    done:
      answer === undefined
        ? null
        : (rows) => ({
            title: answer.items_closed > 0 ? t.close.done(answer.items_closed) : t.close.doneNone,
            detail:
              answer.skipped.length > 0
                ? t.close.skipped(answer.skipped.map(({ line }) => unitOnLine(rows, line)))
                : t.close.doneMore,
          }),
    reset: send.reset,
  };
}

/** Many items with one file: to record them or to close them. */
export function AccountFiles({
  communityId,
  units,
}: {
  communityId: string;
  units: readonly UnitResponse[];
}) {
  const open = useOpen(communityId, units);
  const close = useClose(communityId, units);
  return <CsvCard id="account-files" title={t.title} tasks={[open, close]} />;
}
