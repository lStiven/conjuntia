import { useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { useRef, useState, type ReactNode } from "react";
import { ApiError } from "../../api/client";
import {
  getListItemsCommunitiesCommunityIdAccountStatusUnitsUnitIdItemsGetQueryKey,
  useCloseItemCommunitiesCommunityIdAccountStatusItemsItemIdClosePost,
  useCloseItemsCommunitiesCommunityIdAccountStatusItemsClosePost,
  useListItemsCommunitiesCommunityIdAccountStatusUnitsUnitIdItemsGet,
  useMarkItemCommunitiesCommunityIdAccountStatusUnitsUnitIdItemsPost,
  useOpenItemsCommunitiesCommunityIdAccountStatusItemsPost,
} from "../../api/generated/account-status/account-status";
import { useListUnitsCommunitiesCommunityIdUnitsGet } from "../../api/generated/communities/communities";
import type { ItemKind, ItemResponse, UnitResponse } from "../../api/generated/model";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import "../communities/communities.css";
import "./account-status.css";
import { describeError, type Problem } from "./problem";
import { texts } from "./texts";
import { dayOf, findUnit, instantDay } from "./unitSearch";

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
      <nav aria-label="Ruta" className="crumb">
        <Link to="/c/$communityId" params={{ communityId }}>
          {t.back}
        </Link>
      </nav>
      <header className="units-head">
        <h1 ref={heading} tabIndex={-1}>
          {t.title}
        </h1>
        <p>{t.intro}</p>
      </header>
      {units.isPending && (
        <SkeletonStatus label={t.loading} className="panel">
          <Skeleton width="40%" height="20px" />
          <Skeleton height="48px" />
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
      <div className="account-files">
        <OpenFileCard communityId={communityId} />
        <CloseFileCard communityId={communityId} />
      </div>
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
          <Skeleton height="18px" />
          <Skeleton height="18px" />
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
        <fieldset className="rule-options">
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

function OpenFileCard({ communityId }: { communityId: string }) {
  const queryClient = useQueryClient();
  // One key per file picked: a file sent again (a retry after a lost answer) changes nothing.
  const [key, setKey] = useState<string | undefined>(undefined);
  const send = useOpenItemsCommunitiesCommunityIdAccountStatusItemsPost({
    mutation: { onSuccess: () => refreshItems(queryClient, communityId) },
    request: key === undefined ? undefined : { headers: { "Idempotency-Key": key } },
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
      onPick={() => {
        send.reset();
        setKey(crypto.randomUUID());
      }}
      onSend={(file) => send.mutate({ communityId, data: file })}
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
  // One key per file picked: a file sent again (a retry after a lost answer) changes nothing.
  const [key, setKey] = useState<string | undefined>(undefined);
  const send = useCloseItemsCommunitiesCommunityIdAccountStatusItemsClosePost({
    mutation: { onSuccess: () => refreshItems(queryClient, communityId) },
    request: key === undefined ? undefined : { headers: { "Idempotency-Key": key } },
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
      onPick={() => {
        send.reset();
        setKey(crypto.randomUUID());
      }}
      onSend={(file) => send.mutate({ communityId, data: file })}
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
  const input = useRef<HTMLInputElement>(null);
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
        <label className="field">
          {t.file.label}
          <input
            key={inputKey}
            ref={input}
            type="file"
            disabled={pending}
            accept=".csv,text/csv"
            aria-describedby={hasProblem ? `${id}-help ${id}-problem` : `${id}-help`}
            onChange={(event) => {
              setFile(event.target.files?.[0] ?? null);
              setMissingFile(false);
              onPick();
            }}
          />
        </label>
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
