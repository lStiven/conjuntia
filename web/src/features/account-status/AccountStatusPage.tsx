import { useMutation, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { useRef, useState, type ReactNode } from "react";
import { ApiError } from "../../api/client";
import { accountOf, getAccessToken, getSessionGeneration } from "../../auth/session";
import {
  closeItemsCommunitiesCommunityIdAccountStatusItemsClosePost,
  getListItemsCommunitiesCommunityIdAccountStatusUnitsUnitIdItemsGetQueryKey,
  openItemsCommunitiesCommunityIdAccountStatusItemsPost,
  useCloseItemCommunitiesCommunityIdAccountStatusItemsItemIdClosePost,
  useListItemsCommunitiesCommunityIdAccountStatusUnitsUnitIdItemsGet,
  useMarkItemCommunitiesCommunityIdAccountStatusUnitsUnitIdItemsPost,
} from "../../api/generated/account-status/account-status";
import { useListUnitsCommunitiesCommunityIdUnitsGet } from "../../api/generated/communities/communities";
import type { ItemKind, ItemResponse, UnitResponse } from "../../api/generated/model";
import { Deck, Slide } from "../../components/deck/Deck";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { CSV_FILE, FileDrop } from "../../components/file-drop/FileDrop";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus, SkeletonTable } from "../../components/skeleton/Skeleton";
import { findUnit } from "../communities";
import "../communities/communities.css";
import "./account-status.css";
import { prepareKey, type Operation } from "./operationKeys";
import { describeError, SessionChanged, type Problem } from "./problem";
import { tokenSettled } from "./tokenSettled";
import { texts } from "./texts";
import { dayOf, instantDay } from "./dates";
import { ItemDetail } from "./ItemDetail";

const t = texts;

const KINDS: readonly ItemKind[] = ["administration_fee", "fine", "other"];

function statusOf(error: unknown): number | null {
  return error instanceof ApiError ? error.status : null;
}

/**
 * Screen 1.4: whether a unit has outstanding items. An administrator looks a unit up by tower
 * and number, registers or closes its items, or loads and closes many with a CSV. Nothing here
 * is money: the backend keeps a kind, a reason and a date, never an amount.
 */
export function AccountStatusPage() {
  const { communityId } = useParams({ from: "/c/$communityId/estado-de-cuenta" });
  const units = useListUnitsCommunitiesCommunityIdUnitsGet(communityId);
  const heading = usePageHeading(t.title);
  const [looked, setLooked] = useState<{ tower: string; number: string } | null>(null);
  const unit =
    looked !== null && units.isSuccess
      ? findUnit(units.data, looked.tower, looked.number)
      : undefined;

  return (
    <div className="units account">
      <header className="units-head">
        <h1 ref={heading} tabIndex={-1}>
          {t.title}
        </h1>
        <p>{t.intro}</p>
      </header>
      <Deck label={t.title} by="tabs">
        <Slide name={t.tabs.search}>
          {units.isPending && (
            // The search card as it will be: real title, labels and hint; only the boxes are grey.
            <SkeletonStatus label={t.loading} className="skeleton-contents">
              <section className="panel" aria-hidden="true">
                <div className="panel-head">
                  <h2>{t.search.title}</h2>
                </div>
                <div className="account-search">
                  <div className="field">
                    {t.search.tower}
                    <Skeleton height="48px" />
                  </div>
                  <div className="field">
                    {t.search.number}
                    <Skeleton height="48px" />
                  </div>
                  <Skeleton height="48px" width="120px" />
                </div>
                <p className="muted">{t.search.towerHint}</p>
              </section>
            </SkeletonStatus>
          )}
          {units.isError && <LoadError error={units.error} retry={() => void units.refetch()} />}
          {units.isSuccess && (
            <>
              <SearchCard
                empty={units.data.length === 0}
                notFound={looked !== null && unit === undefined}
                looked={looked}
                onSearch={setLooked}
              />
              {unit !== undefined && (
                <UnitSection key={unit.id} communityId={communityId} unit={unit} />
              )}
            </>
          )}
        </Slide>
        <div className="account-files deck-group">
          <Slide name={t.tabs.open}>
            <OpenFileCard communityId={communityId} />
          </Slide>
          <Slide name={t.tabs.close}>
            <CloseFileCard communityId={communityId} />
          </Slide>
        </div>
      </Deck>
    </div>
  );
}

function LoadError({ error, retry }: { error: unknown; retry: () => void }) {
  const status = statusOf(error);
  const message =
    status === 401
      ? t.sessionEnded
      : status === 403
        ? t.forbidden
        : status === 404
          ? t.notFound
          : t.loadFailed;
  return (
    <div className="panel">
      <p className="notice warn" role="alert">
        <StateShape shape="warn" />
        <span>{message}</span>
      </p>
      <div className="actions">
        {status === 401 ? (
          <Link to="/ingresar" className="btn main">
            {t.signIn}
          </Link>
        ) : (
          status !== 403 &&
          status !== 404 && (
            <button type="button" className="btn" onClick={retry}>
              {t.retry}
            </button>
          )
        )}
      </div>
    </div>
  );
}

/**
 * A unit's items that did not load. Some answers are final and a retry cannot help: the session
 * is over (sign in), the person lost the permission, or the unit is gone. The rest can be tried again.
 */
function ItemsError({ error, retry }: { error: unknown; retry: () => void }) {
  const status = statusOf(error);
  const message =
    status === 401
      ? t.sessionEnded
      : status === 403
        ? t.forbidden
        : status === 404
          ? t.unit.notFound
          : t.unit.failed;
  return (
    <>
      <p className="notice warn" role="alert">
        <StateShape shape="warn" />
        <span>{message}</span>
      </p>
      <div className="actions">
        {status === 401 ? (
          <Link to="/ingresar" className="btn main">
            {t.signIn}
          </Link>
        ) : (
          status !== 403 &&
          status !== 404 && (
            <button type="button" className="btn" onClick={retry}>
              {t.retry}
            </button>
          )
        )}
      </div>
    </>
  );
}

function SearchCard({
  empty,
  notFound,
  looked,
  onSearch,
}: {
  empty: boolean;
  notFound: boolean;
  looked: { tower: string; number: string } | null;
  onSearch: (value: { tower: string; number: string }) => void;
}) {
  const [tower, setTower] = useState("");
  const [number, setNumber] = useState("");
  const [missing, setMissing] = useState(false);
  const numberInput = useRef<HTMLInputElement>(null);
  const problem = missing
    ? t.search.missing
    : empty
      ? t.search.noUnits
      : notFound && looked !== null
        ? t.search.notFound(looked.tower, looked.number)
        : null;

  return (
    <section className="panel" aria-labelledby="account-search">
      <div className="panel-head">
        <h2 id="account-search">{t.search.title}</h2>
      </div>
      <form
        className="account-search"
        onSubmit={(event) => {
          event.preventDefault();
          // A unit may belong to no tower (houses): only the number is required.
          if (number.trim() === "") {
            setMissing(true);
            numberInput.current?.focus();
            return;
          }
          setMissing(false);
          onSearch({ tower: tower.trim(), number: number.trim() });
        }}
      >
        <label className="field">
          {t.search.tower}
          <input
            value={tower}
            autoComplete="off"
            aria-describedby={
              problem === null ? "account-tower-hint" : "account-tower-hint account-search-problem"
            }
            onChange={(event) => {
              setTower(event.target.value);
              setMissing(false);
            }}
          />
        </label>
        <label className="field">
          {t.search.number}
          <input
            ref={numberInput}
            value={number}
            autoComplete="off"
            aria-describedby={problem === null ? undefined : "account-search-problem"}
            onChange={(event) => {
              setNumber(event.target.value);
              setMissing(false);
            }}
          />
        </label>
        <button type="submit" className="btn main">
          {t.search.submit}
        </button>
      </form>
      <p className="muted" id="account-tower-hint">
        {t.search.towerHint}
      </p>
      {problem !== null && (
        <p className="notice warn" id="account-search-problem" role="alert">
          <StateShape shape="warn" />
          <span>{problem}</span>
        </p>
      )}
    </section>
  );
}

function UnitSection({ communityId, unit }: { communityId: string; unit: UnitResponse }) {
  const items = useListItemsCommunitiesCommunityIdAccountStatusUnitsUnitIdItemsGet(
    communityId,
    unit.id,
  );
  return (
    <div className="account-unit">
      <ItemsCard communityId={communityId} unit={unit} items={items} />
      <RegisterCard communityId={communityId} unitId={unit.id} />
    </div>
  );
}

function ItemsCard({
  communityId,
  unit,
  items,
}: {
  communityId: string;
  unit: UnitResponse;
  items: UseQueryResult<ItemResponse[]>;
}) {
  const queryClient = useQueryClient();
  const [closed, setClosed] = useState(false);
  // The item just closed: its row is tinted for a moment so the change is seen where it happened.
  const [fresh, setFresh] = useState<string | null>(null);
  const [detail, setDetail] = useState<ItemResponse | null>(null);
  const listKey = getListItemsCommunitiesCommunityIdAccountStatusUnitsUnitIdItemsGetQueryKey(
    communityId,
    unit.id,
  );
  const close = useCloseItemCommunitiesCommunityIdAccountStatusItemsItemIdClosePost({
    mutation: {
      onMutate: () => {
        setClosed(false);
        setFresh(null);
      },
      onSuccess: (item) => {
        setClosed(true);
        setFresh(item.id);
      },
      // Success or a 409 (someone closed it first): the list is read again either way.
      onSettled: async () => queryClient.invalidateQueries({ queryKey: listKey }),
    },
  });
  const problem = close.isError ? describeError(close.error, "close") : null;

  return (
    <section className="panel" aria-labelledby="account-unit">
      <div className="panel-head">
        <h2 id="account-unit">{t.unit.title(unit.tower, unit.number)}</h2>
        {items.isSuccess &&
          (items.data.some((item) => item.valid_until === null) ? (
            <span className="state-tag bad">
              <StateShape shape="bad" />
              {t.unit.owing}
            </span>
          ) : (
            <span className="state-tag ok">
              <StateShape shape="ok" />
              {t.unit.goodStanding}
            </span>
          ))}
      </div>
      {items.isPending && (
        <SkeletonStatus label={t.unit.loading}>
          <SkeletonTable
            wrapClassName="table-wrap"
            columns={[
              { label: t.unit.pending },
              { label: t.unit.incurred },
              { label: t.unit.state },
              { label: t.unit.actions, hiddenLabel: true },
            ]}
            rows={3}
          />
        </SkeletonStatus>
      )}
      {items.isError && <ItemsError error={items.error} retry={() => void items.refetch()} />}
      {items.isSuccess &&
        (items.data.length === 0 ? (
          <p className="notice info">
            <StateShape shape="info" />
            <span>{t.unit.empty}</span>
          </p>
        ) : (
          // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a scrollable area must be reachable by keyboard (WCAG 2.1.1)
          <section className="table-wrap" aria-label={t.unit.caption} tabIndex={0}>
            <table>
              <caption className="sr-only">{t.unit.caption}</caption>
              <thead>
                <tr>
                  <th scope="col">{t.unit.pending}</th>
                  <th scope="col" className="col-date">
                    {t.unit.incurred}
                  </th>
                  <th scope="col">{t.unit.state}</th>
                  <th scope="col">
                    <span className="sr-only">{t.unit.actions}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {items.data.map((item) => (
                  <tr key={item.id} className={item.id === fresh ? "is-fresh" : undefined}>
                    <td className="wrap">
                      <strong>{t.kinds[item.kind]}</strong>
                      <span className="muted">{item.reason}</span>
                      {/* Where the date column is folded away (a phone), it rides under the reason. */}
                      <span className="muted item-date">
                        {t.unit.incurredOn(dayOf(item.incurred_on))}
                      </span>
                    </td>
                    <td className="col-date">{dayOf(item.incurred_on)}</td>
                    <td className="wrap">
                      {item.valid_until === null ? (
                        <span className="state-tag warn">
                          <StateShape shape="warn" />
                          {t.unit.open}
                        </span>
                      ) : (
                        <span className="state-tag ok">
                          <StateShape shape="ok" />
                          {t.unit.closedOn(instantDay(item.valid_until))}
                        </span>
                      )}
                    </td>
                    <td>
                      <button
                        type="button"
                        className="link-button"
                        aria-label={t.unit.detailLabel(item.reason)}
                        onClick={() => setDetail(item)}
                      >
                        {t.unit.detail}
                      </button>{" "}
                      {item.valid_until === null && (
                        <button
                          type="button"
                          className="link-button"
                          aria-label={t.unit.closeLabel(item.reason)}
                          aria-disabled={close.isPending}
                          onClick={() => {
                            if (!close.isPending) {
                              close.mutate({ communityId, itemId: item.id });
                            }
                          }}
                        >
                          {close.isPending && close.variables.itemId === item.id
                            ? t.unit.closing
                            : t.unit.close}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        ))}
      <div aria-live="polite">
        {problem !== null && (
          <p className="notice warn" role="alert">
            <StateShape shape="warn" />
            <span>{problem.message}</span>
          </p>
        )}
        {closed && close.isSuccess && (
          <p className="notice ok">
            <StateShape shape="ok" />
            <span>{t.unit.closed}</span>
          </p>
        )}
      </div>
      <p className="muted">{t.unit.note}</p>
      {detail !== null && (
        <ItemDetail
          item={detail}
          unit={t.unit.title(unit.tower, unit.number)}
          onClose={() => setDetail(null)}
        />
      )}
    </section>
  );
}

function RegisterCard({ communityId, unitId }: { communityId: string; unitId: string }) {
  const queryClient = useQueryClient();
  const reasonInput = useRef<HTMLInputElement>(null);
  const [kind, setKind] = useState<ItemKind>("administration_fee");
  const [reason, setReason] = useState("");
  const [date, setDate] = useState("");
  const [missingReason, setMissingReason] = useState(false);
  const listKey = getListItemsCommunitiesCommunityIdAccountStatusUnitsUnitIdItemsGetQueryKey(
    communityId,
    unitId,
  );
  const mark = useMarkItemCommunitiesCommunityIdAccountStatusUnitsUnitIdItemsPost({
    mutation: {
      onSuccess: async () => {
        setReason("");
        setDate("");
        await queryClient.invalidateQueries({ queryKey: listKey });
      },
    },
  });
  const problem = mark.isError ? describeError(mark.error, "register") : null;
  const shown = missingReason ? t.register.noReason : (problem?.message ?? null);

  return (
    <section className="panel" aria-labelledby="account-register">
      <div className="panel-head">
        <h2 id="account-register">{t.register.title}</h2>
      </div>
      <form
        className="account-form"
        onSubmit={(event) => {
          event.preventDefault();
          if (mark.isPending) {
            return; // aria-disabled, not disabled: focus stays on the button
          }
          if (reason.trim() === "") {
            setMissingReason(true);
            reasonInput.current?.focus();
            return;
          }
          mark.mutate({
            communityId,
            unitId,
            data: { kind, reason: reason.trim(), incurred_on: date === "" ? null : date },
          });
        }}
      >
        {/* While a registration is in flight its fields hold still (read-only, kind locked), so
            the guard above stays on and the same reason cannot be sent twice. */}
        <fieldset className="rule-options" disabled={mark.isPending}>
          <legend>{t.register.kind}</legend>
          {KINDS.map((option) => (
            <label key={option} className="rule-option">
              <input
                type="radio"
                name="kind"
                checked={kind === option}
                onChange={() => setKind(option)}
              />
              {t.kindOptions[option]}
            </label>
          ))}
        </fieldset>
        <label className="field">
          {t.register.reason}
          <input
            ref={reasonInput}
            value={reason}
            maxLength={200}
            autoComplete="off"
            readOnly={mark.isPending}
            aria-describedby="account-reason-hint"
            onChange={(event) => {
              setReason(event.target.value);
              setMissingReason(false);
              // Resetting a request still in flight would make it look idle and let the form
              // be sent twice: the answer is cleared only once it has settled.
              if (!mark.isPending) {
                mark.reset();
              }
            }}
          />
          <span className="muted" id="account-reason-hint">
            {t.register.reasonHint}
          </span>
        </label>
        <label className="field">
          {t.register.date}
          <input
            type="date"
            value={date}
            readOnly={mark.isPending}
            aria-describedby="account-date-hint"
            onChange={(event) => {
              setDate(event.target.value);
              if (!mark.isPending) {
                mark.reset();
              }
            }}
          />
          <span className="muted" id="account-date-hint">
            {t.register.dateHint}
          </span>
        </label>
        <div className="actions">
          <button type="submit" className="btn main" aria-disabled={mark.isPending}>
            {mark.isPending ? t.register.submitting : t.register.submit}
          </button>
        </div>
      </form>
      <div aria-live="polite">
        {shown !== null && (
          <p className="notice warn" role="alert">
            <StateShape shape="warn" />
            <span>{shown}</span>
          </p>
        )}
        {mark.isSuccess && (
          <p className="notice ok">
            <StateShape shape="ok" />
            <span>{t.register.done}</span>
          </p>
        )}
      </div>
    </section>
  );
}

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

function OpenFileCard({ communityId }: { communityId: string }) {
  const queryClient = useQueryClient();
  const send = useMutation({
    mutationFn: (file: File) =>
      sendWithKey(communityId, "open", file, (headers) =>
        openItemsCommunitiesCommunityIdAccountStatusItemsPost(communityId, file, { headers }),
      ),
    onSuccess: () => refreshItems(queryClient, communityId),
  });
  return (
    <FileCard
      id="account-open"
      title={t.open.title}
      help={t.open.help}
      submit={t.open.submit}
      pending={send.isPending}
      problem={send.isError ? describeError(send.error, "file") : null}
      done={send.isSuccess}
      onPick={() => send.reset()}
      onSend={(file) => send.mutate(file)}
      result={
        send.isSuccess ? (
          <div className="notice ok">
            <StateShape shape="ok" />
            <p>
              <strong>{t.open.done}.</strong> {t.open.count(send.data.items_opened)}
            </p>
          </div>
        ) : null
      }
    />
  );
}

function CloseFileCard({ communityId }: { communityId: string }) {
  const queryClient = useQueryClient();
  const send = useMutation({
    mutationFn: (file: File) =>
      sendWithKey(communityId, "close", file, (headers) =>
        closeItemsCommunitiesCommunityIdAccountStatusItemsClosePost(communityId, file, { headers }),
      ),
    onSuccess: () => refreshItems(queryClient, communityId),
  });
  return (
    <FileCard
      id="account-close"
      title={t.close.title}
      help={t.close.help}
      submit={t.close.submit}
      pending={send.isPending}
      problem={send.isError ? describeError(send.error, "file") : null}
      done={send.isSuccess}
      onPick={() => send.reset()}
      onSend={(file) => send.mutate(file)}
      result={
        send.isSuccess ? (
          <div className="notice ok">
            <StateShape shape="ok" />
            <div>
              <p>
                <strong>{t.close.done}.</strong> {t.close.count(send.data.items_closed)}
              </p>
              {send.data.skipped.length > 0 && (
                <>
                  <p>{t.close.skipped(send.data.skipped.length)}</p>
                  <ul className="row-errors">
                    {send.data.skipped.map((row) => (
                      <li key={`${String(row.line)}-${row.reason}`}>
                        <strong>{t.problems.row(row.line)}</strong>{" "}
                        <span className="muted">
                          ({t.problems.detail}: <span lang="en">{row.reason}</span>)
                        </span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </div>
          </div>
        ) : null
      }
    />
  );
}

function FileCard({
  id,
  title,
  help,
  submit,
  pending,
  problem,
  done,
  onPick,
  onSend,
  result,
}: {
  id: string;
  title: string;
  help: string;
  submit: string;
  pending: boolean;
  problem: Problem | null;
  /** The file was applied: it is let go, so sending it again takes picking a file again. */
  done: boolean;
  onPick: () => void;
  onSend: (file: File) => void;
  result: ReactNode;
}) {
  const input = useRef<HTMLButtonElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [missingFile, setMissingFile] = useState(false);
  const hasProblem = problem !== null || missingFile;
  // Bumped when the file is applied, so the input empties too.
  const [inputKey, setInputKey] = useState(0);
  const [wasDone, setWasDone] = useState(false);
  if (done !== wasDone) {
    setWasDone(done);
    if (done) {
      setFile(null);
      setInputKey(inputKey + 1);
    }
  }

  return (
    <section className="panel" aria-labelledby={id}>
      <div className="panel-head">
        <h2 id={id}>{title}</h2>
      </div>
      <p className="muted" id={`${id}-help`}>
        {help}
      </p>
      <form
        className="upload"
        onSubmit={(event) => {
          event.preventDefault();
          if (pending) {
            return; // aria-disabled, not disabled: focus stays on the button
          }
          if (file === null) {
            setMissingFile(true);
            input.current?.focus();
            return;
          }
          onSend(file);
        }}
      >
        <div className="field">
          {t.file.label}
          <FileDrop
            label={t.file.label}
            kind={CSV_FILE}
            zoneRef={input}
            resetKey={inputKey}
            disabled={pending}
            describedBy={hasProblem ? `${id}-help ${id}-problem` : `${id}-help`}
            onPick={onPick}
            onFiles={(files) => {
              setFile(files[0] ?? null);
              setMissingFile(false);
            }}
          />
        </div>
        <button type="submit" className="btn main" aria-disabled={pending}>
          {pending ? t.file.submitting : submit}
        </button>
      </form>
      {hasProblem && (
        <div className="notice bad" id={`${id}-problem`}>
          <StateShape shape="bad" />
          <div>
            <p role="alert">{problem === null ? t.file.noFile : problem.message}</p>
            {problem !== null && problem.rows.length > 0 && (
              <>
                <p>{t.problems.rejectedList}</p>
                <ul className="row-errors">
                  {problem.rows.map((row) => (
                    <li key={`${String(row.line)}-${row.message}`}>
                      <strong>{t.problems.row(row.line)}</strong>{" "}
                      <span className="muted">
                        ({t.problems.detail}: <span lang="en">{row.message}</span>)
                      </span>
                    </li>
                  ))}
                </ul>
                {problem.truncated && <p>{t.problems.truncated}</p>}
              </>
            )}
            {problem?.signInInstead === true && (
              <Link to="/ingresar" className="btn main">
                {t.signIn}
              </Link>
            )}
          </div>
        </div>
      )}
      <div aria-live="polite">{result}</div>
    </section>
  );
}
