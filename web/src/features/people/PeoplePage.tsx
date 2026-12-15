import { keepPreviousData, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "@tanstack/react-router";
import { useDeferredValue, useState, type SubmitEvent } from "react";
import { useListUnitsCommunitiesCommunityIdUnitsGet } from "../../api/generated/communities/communities";
import type { UnitResponse } from "../../api/generated/model";
import {
  getListPeopleCommunitiesCommunityIdPeopleGetQueryKey,
  useCompleteLinkCommunitiesCommunityIdPeoplePersonIdInvitationPost,
  useListPeopleCommunitiesCommunityIdPeopleGet,
  useMyStandingCommunitiesCommunityIdMeGet,
} from "../../api/generated/residents/residents";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus, SkeletonTable } from "../../components/skeleton/Skeleton";
import { describeProblem, statusOf } from "./problem";
import { texts } from "./texts";
import "../communities/communities.css";
import "./people.css";

const t = texts;
const PAGE = 20;
/** Rows the directory skeleton reserves: a page holds up to 20, but a screenful is enough. */
const PAGE_ROWS = 8;

type Filter = "all" | "with" | "without";

/** Compares tower and number the way the account status screen does: case and edges ignored. */
function same(a: string, b: string): boolean {
  return a.trim().toLocaleLowerCase("es-CO") === b.trim().toLocaleLowerCase("es-CO");
}

/**
 * "Residentes" (screen 1.2's entry): people are registered from their unit, so the screen finds
 * the unit by tower and number; whoever configures the community also gets the directory of
 * adults (`GET /people`) with its search, account filter and invitation resend.
 */
export function PeoplePage() {
  const { communityId } = useParams({ from: "/c/$communityId/residentes" });
  const standing = useMyStandingCommunitiesCommunityIdMeGet(communityId);
  const heading = usePageHeading(t.finder.title);
  const mayList = standing.data?.permissions.includes("community.configure") === true;
  return (
    <div className="units people">
      <header className="units-head">
        <h1 ref={heading} tabIndex={-1}>
          {t.finder.title}
        </h1>
        <p>{t.finder.intro}</p>
      </header>
      <UnitFinder communityId={communityId} />
      {mayList && <Directory communityId={communityId} />}
    </div>
  );
}

function UnitFinder({ communityId }: { communityId: string }) {
  const units = useListUnitsCommunitiesCommunityIdUnitsGet(communityId);
  const navigate = useNavigate();
  const [tower, setTower] = useState("");
  const [number, setNumber] = useState("");
  const [missing, setMissing] = useState(false);

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const found: UnitResponse | undefined = units.data?.find(
      (unit) => same(unit.tower, tower) && same(unit.number, number),
    );
    if (found === undefined) {
      setMissing(true);
      return;
    }
    setMissing(false);
    void navigate({
      to: "/c/$communityId/unidades/$unitId",
      params: { communityId, unitId: found.id },
    });
  }

  return (
    <section className="panel" aria-labelledby="finder">
      <div className="panel-head">
        <h2 id="finder">{t.finder.searchTitle}</h2>
      </div>
      {units.isPending ? (
        <SkeletonStatus label={t.finder.loadingUnits} className="inline-form">
          <div className="field" aria-hidden="true">
            {t.finder.tower}
            <Skeleton height="48px" />
          </div>
          <div className="field" aria-hidden="true">
            {t.finder.number}
            <Skeleton height="48px" />
          </div>
          <Skeleton width="120px" height="44px" />
        </SkeletonStatus>
      ) : units.isError ? (
        <p className="notice warn" role="alert">
          <StateShape shape="warn" />
          <span>
            {statusOf(units.error) === 403 ? t.problems.forbidden.load : t.finder.unitsFailed}
          </span>
        </p>
      ) : units.data.length === 0 ? (
        <p className="notice info">
          <StateShape shape="info" />
          <span>
            {t.finder.noUnits}{" "}
            <Link to="/c/$communityId/unidades" params={{ communityId }}>
              {t.finder.units}
            </Link>
          </span>
        </p>
      ) : (
        <form className="inline-form" onSubmit={submit}>
          <label className="field">
            {t.finder.tower}
            <input
              value={tower}
              required
              onChange={(event) => {
                setTower(event.target.value);
                setMissing(false);
              }}
            />
          </label>
          <label className="field">
            {t.finder.number}
            <input
              value={number}
              required
              onChange={(event) => {
                setNumber(event.target.value);
                setMissing(false);
              }}
            />
          </label>
          <button type="submit" className="btn main">
            {t.finder.open}
          </button>
          {missing && (
            <p className="notice warn" role="alert">
              <StateShape shape="warn" />
              <span>{t.finder.notFound}</span>
            </p>
          )}
        </form>
      )}
    </section>
  );
}

function Directory({ communityId }: { communityId: string }) {
  const queryClient = useQueryClient();
  const [typed, setTyped] = useState("");
  const q = useDeferredValue(typed.trim());
  const [filter, setFilter] = useState<Filter>("all");
  const [offset, setOffset] = useState(0);
  const [note, setNote] = useState<{ ok: boolean; message: string } | null>(null);
  const params = {
    limit: PAGE,
    offset,
    ...(q === "" ? {} : { q }),
    ...(filter === "all" ? {} : { with_account: filter === "with" }),
  };
  const people = useListPeopleCommunitiesCommunityIdPeopleGet(communityId, params, {
    query: { placeholderData: keepPreviousData },
  });
  const invite = useCompleteLinkCommunitiesCommunityIdPeoplePersonIdInvitationPost({
    mutation: {
      onSuccess: async (answer) => {
        setNote({
          ok: true,
          message: answer.outcome === "linked" ? t.actions.linked : t.actions.invited,
        });
        await queryClient.invalidateQueries({
          queryKey: getListPeopleCommunitiesCommunityIdPeopleGetQueryKey(communityId),
        });
      },
      onError: (error) => {
        setNote({ ok: false, message: describeProblem(error, "invite").message });
      },
    },
  });

  return (
    <section className="panel" aria-labelledby="directory">
      <div className="panel-head">
        <h2 id="directory">{t.directory.title}</h2>
        {people.isSuccess && <span className="muted">{t.directory.total(people.data.total)}</span>}
      </div>
      <p className="muted">{t.directory.intro}</p>
      <div className="inline-form">
        <label className="field">
          {t.directory.search}
          <input
            type="search"
            value={typed}
            maxLength={200}
            onChange={(event) => {
              setTyped(event.target.value);
              setOffset(0);
            }}
          />
        </label>
        <fieldset className="rule-options">
          <legend>{t.directory.filter}</legend>
          {(
            [
              ["all", t.directory.all],
              ["with", t.directory.withAccount],
              ["without", t.directory.withoutAccount],
            ] as const
          ).map(([value, label]) => (
            <label key={value} className="rule-option">
              <input
                type="radio"
                name="account-filter"
                checked={filter === value}
                onChange={() => {
                  setFilter(value);
                  setOffset(0);
                }}
              />
              {label}
            </label>
          ))}
        </fieldset>
      </div>
      {note !== null &&
        (note.ok ? (
          <output className="notice ok">
            <StateShape shape="ok" />
            <span>{note.message}</span>
          </output>
        ) : (
          <p className="notice warn" role="alert">
            <StateShape shape="warn" />
            <span>{note.message}</span>
          </p>
        ))}
      {people.isPending ? (
        <SkeletonStatus label={t.directory.loading} className="skeleton-contents">
          <SkeletonTable
            wrapClassName="table-wrap"
            columns={[
              { label: t.directory.name },
              { label: t.directory.account },
              { label: t.directory.actions },
            ]}
            rows={PAGE_ROWS}
          />
        </SkeletonStatus>
      ) : people.isError ? (
        <>
          <p className="notice warn" role="alert">
            <StateShape shape="warn" />
            <span>{t.directory.failed}</span>
          </p>
          <button
            type="button"
            className="btn"
            onClick={() => {
              void people.refetch();
            }}
          >
            {t.directory.retry}
          </button>
        </>
      ) : (
        <>
          {people.data.items.length === 0 ? (
            <p className="muted">{t.directory.empty}</p>
          ) : (
            // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a scrollable area must be reachable by keyboard (WCAG 2.1.1)
            <section className="table-wrap" aria-label={t.directory.caption} tabIndex={0}>
              <table>
                <caption className="sr-only">{t.directory.caption}</caption>
                <thead>
                  <tr>
                    <th scope="col">{t.directory.name}</th>
                    <th scope="col">{t.directory.account}</th>
                    <th scope="col">{t.directory.actions}</th>
                  </tr>
                </thead>
                <tbody>
                  {people.data.items.map((person) => (
                    <tr key={person.id}>
                      <td>{person.full_name}</td>
                      <td>
                        <span className={`pill ${person.has_account ? "ok" : "info"}`}>
                          {person.has_account
                            ? t.directory.withAccount
                            : t.directory.withoutAccount}
                        </span>
                      </td>
                      <td>
                        {!person.has_account && (
                          <button
                            type="button"
                            className="btn small"
                            disabled={invite.isPending}
                            aria-label={`${t.actions.resend}: ${person.full_name}`}
                            onClick={() => {
                              setNote(null);
                              invite.mutate({ communityId, personId: person.id });
                            }}
                          >
                            {t.actions.resend}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}
          {people.data.unlisted_household_members > 0 && (
            <p className="muted">{t.directory.unlisted(people.data.unlisted_household_members)}</p>
          )}
          <div className="pager">
            <button
              type="button"
              className="btn small"
              disabled={offset === 0}
              onClick={() => {
                setOffset(Math.max(0, offset - PAGE));
              }}
            >
              {t.directory.previous}
            </button>
            {people.data.total > 0 && (
              <span className="muted">
                {t.directory.range(
                  offset + 1,
                  Math.min(offset + PAGE, people.data.total),
                  people.data.total,
                )}
              </span>
            )}
            <button
              type="button"
              className="btn small"
              disabled={offset + PAGE >= people.data.total}
              onClick={() => {
                setOffset(offset + PAGE);
              }}
            >
              {t.directory.next}
            </button>
          </div>
        </>
      )}
    </section>
  );
}
