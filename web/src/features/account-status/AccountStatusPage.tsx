import { useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearch } from "@tanstack/react-router";
import { useRef, useState } from "react";
import { ApiError } from "../../api/client";
import {
  getListItemsCommunitiesCommunityIdAccountStatusUnitsUnitIdItemsGetQueryKey,
  useCloseItemCommunitiesCommunityIdAccountStatusItemsItemIdClosePost,
  useListItemsCommunitiesCommunityIdAccountStatusUnitsUnitIdItemsGet,
  useMarkItemCommunitiesCommunityIdAccountStatusUnitsUnitIdItemsPost,
} from "../../api/generated/account-status/account-status";
import { useListUnitsCommunitiesCommunityIdUnitsGet } from "../../api/generated/communities/communities";
import type { ItemKind, ItemResponse, UnitResponse } from "../../api/generated/model";
import { CsvCardSkeleton } from "../../components/csv-card/CsvCardSkeleton";
import { Deck, Slide } from "../../components/deck/Deck";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { StateShape } from "../../components/shapes";
import { SkeletonStatus, SkeletonTable } from "../../components/skeleton/Skeleton";
import { FinderSkeleton, UnitFinder } from "../communities";
import "../communities/communities.css";
import "./account-status.css";
import { AccountFiles } from "./AccountFiles";
import { describeError } from "./problem";
import { texts } from "./texts";
import { dayOf, instantDay } from "./dates";
import { ItemDetail } from "./ItemDetail";

const t = texts;

const KINDS: readonly ItemKind[] = ["administration_fee", "fine", "other"];

function statusOf(error: unknown): number | null {
  return error instanceof ApiError ? error.status : null;
}

/**
 * Screen 1.4: whether a unit has outstanding items. An administrator looks a unit up,
 * registers or closes its items, or records and closes many with a file. Nothing here
 * is money: the backend keeps a kind, a reason and a date, never an amount.
 */
export function AccountStatusPage() {
  const { communityId } = useParams({ from: "/c/$communityId/estado-de-cuenta" });
  const units = useListUnitsCommunitiesCommunityIdUnitsGet(communityId);
  const heading = usePageHeading(t.title);
  // The unit is in the address, so its own page leads here and "back" returns to the one before.
  const { unidad } = useSearch({ from: "/c/$communityId/estado-de-cuenta" });
  const navigate = useNavigate({ from: "/c/$communityId/estado-de-cuenta" });
  const unit = units.data?.find(({ id }) => id === unidad);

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
                <FinderSkeleton />
              </section>
            </SkeletonStatus>
          )}
          {units.isError && <LoadError error={units.error} retry={() => void units.refetch()} />}
          {units.isSuccess && (
            <>
              <SearchCard
                communityId={communityId}
                units={units.data}
                missing={unidad !== undefined && unit === undefined}
                onPick={({ id }) => void navigate({ search: { unidad: id }, resetScroll: false })}
              />
              {unit !== undefined && (
                <UnitSection key={unit.id} communityId={communityId} unit={unit} />
              )}
            </>
          )}
        </Slide>
        {units.isPending && (
          <Slide name={t.tabs.files}>
            <CsvCardSkeleton title={t.files.title} />
          </Slide>
        )}
        {/* With no units there is nothing a file could be about: the search card says so. */}
        {units.isSuccess && units.data.length > 0 && (
          <Slide name={t.tabs.files}>
            <AccountFiles key={communityId} communityId={communityId} units={units.data} />
          </Slide>
        )}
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
  communityId,
  units,
  missing,
  onPick,
}: {
  communityId: string;
  units: readonly UnitResponse[];
  /** The address names a unit that this community does not have. */
  missing: boolean;
  onPick: (unit: UnitResponse) => void;
}) {
  const problem = units.length === 0 ? t.search.noUnits : missing ? t.unit.notFound : null;
  return (
    <section className="panel" aria-labelledby="account-search">
      <div className="panel-head">
        <h2 id="account-search">{t.search.title}</h2>
      </div>
      {units.length > 0 && (
        <UnitFinder key={communityId} communityId={communityId} units={units} onPick={onPick} />
      )}
      {problem !== null && (
        <p className="notice warn" role="alert">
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
