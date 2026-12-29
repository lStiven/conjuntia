import { useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { useRef, useState } from "react";
import { ApiError } from "../../api/client";
import {
  getListUnitsCommunitiesCommunityIdUnitsGetQueryKey,
  useGetRulesCommunitiesCommunityIdRulesGet,
  useListUnitsCommunitiesCommunityIdUnitsGet,
  useLoadUnitsCommunitiesCommunityIdUnitsPost,
} from "../../api/generated/communities/communities";
import { useMyStandingCommunitiesCommunityIdMeGet } from "../../api/generated/residents/residents";
import type { UnitResponse } from "../../api/generated/model";
import { Deck, Slide } from "../../components/deck/Deck";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { CSV_FILE, FileDrop } from "../../components/file-drop/FileDrop";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus, SkeletonTable } from "../../components/skeleton/Skeleton";
import { barWidth, distanceToHundred, sumCoefficients, withComma } from "./coefficient";
import "./communities.css";
import { describeLoadError } from "./loadProblem";
import { texts } from "./texts";

const t = texts;

/**
 * The community's units: the total loaded against 100 %, the list, and the CSV that creates
 * units. Every number is the backend's decimal string; the total is summed exactly (no floats)
 * and the tolerance is shown only when this person may read the rules.
 */
export function UnitsPage() {
  const { communityId } = useParams({ from: "/c/$communityId/unidades/" });
  const units = useListUnitsCommunitiesCommunityIdUnitsGet(communityId);
  const standing = useMyStandingCommunitiesCommunityIdMeGet(communityId);
  const mayReadRules = standing.data?.permissions.includes("community.configure") === true;
  // The tolerance lives in the rules, which need another permission than the units do.
  const rules = useGetRulesCommunitiesCommunityIdRulesGet(communityId, {
    query: { enabled: mayReadRules },
  });
  const heading = usePageHeading(t.units.title);
  // A convenience, not a control: the upload would answer 403 as well.
  const mayUpload = !(units.isError && statusOf(units.error) === 403);

  return (
    <div className="units">
      <header className="units-head">
        <h1 ref={heading} tabIndex={-1}>
          {t.units.title}
        </h1>
        <p>{t.units.intro}</p>
      </header>
      <Deck label={t.units.title} by="tabs">
        <UnitsBody
          communityId={communityId}
          units={units}
          tolerance={rules.isSuccess ? rules.data.coefficient_tolerance : null}
        />
        {mayUpload && (
          <Slide name={t.units.tabs.upload}>
            <UploadCard key={communityId} communityId={communityId} />
          </Slide>
        )}
      </Deck>
    </div>
  );
}

function statusOf(error: unknown): number | null {
  return error instanceof ApiError ? error.status : null;
}

function UnitsBody({
  communityId,
  units,
  tolerance,
}: {
  communityId: string;
  units: UseQueryResult<UnitResponse[]>;
  tolerance: string | null;
}) {
  if (units.isPending) {
    // The same two panels the list will fill, with their real titles and table header.
    return (
      <SkeletonStatus label={t.units.loading} className="skeleton-contents deck-group">
        <Slide name={t.units.tabs.total}>
          <section className="panel total" aria-hidden="true">
            <div className="panel-head">
              <h2>{t.total.title}</h2>
            </div>
            <div className="total-figure">
              <Skeleton className="skeleton-big" width="60%" />
              <p className="muted">
                <Skeleton className="skeleton-line" width="80%" />
              </p>
            </div>
            <div className="total-detail">
              <Skeleton height="10px" />
              <div className="scale">
                <span>{t.total.scaleStart}</span>
                <span>{t.total.scaleEnd}</span>
              </div>
              <Skeleton height="52px" />
            </div>
          </section>
        </Slide>
        <Slide name={t.units.tabs.list}>
          <div className="panel" aria-hidden="true">
            <div className="panel-head">
              <h2>{t.list.title}</h2>
              <span className="muted">
                <Skeleton className="skeleton-line" width="72px" />
              </span>
            </div>
            <SkeletonTable
              wrapClassName="table-wrap"
              columns={[
                { label: t.list.tower },
                { label: t.list.number },
                { label: t.list.coefficient, numeric: true },
              ]}
            />
          </div>
        </Slide>
      </SkeletonStatus>
    );
  }
  if (units.isError) {
    const status = statusOf(units.error);
    const message =
      status === 401
        ? t.units.sessionEnded
        : status === 403
          ? t.units.forbidden
          : status === 404 || status === 422
            ? t.units.notFound
            : t.units.loadFailed;
    return (
      <Slide name={t.units.tabs.list}>
        <p className="notice warn" role="alert">
          <StateShape shape="warn" />
          <span>{message}</span>
        </p>
        <div className="actions">
          {status === 401 ? (
            <Link to="/ingresar" className="btn main">
              {t.units.signIn}
            </Link>
          ) : (
            status !== 403 &&
            status !== 404 &&
            status !== 422 && (
              <button type="button" className="btn" onClick={() => void units.refetch()}>
                {t.units.retry}
              </button>
            )
          )}
        </div>
      </Slide>
    );
  }
  const list = units.data;
  return (
    <>
      {list.length > 0 && (
        <Slide name={t.units.tabs.total}>
          <TotalCard
            communityId={communityId}
            coefficients={list.map((unit) => unit.coefficient)}
            tolerance={tolerance}
          />
        </Slide>
      )}
      <Slide name={t.units.tabs.list}>
        <div className="panel">
          <div className="panel-head">
            <h2 id="units-list">{t.list.title}</h2>
            <span className="muted">{t.units.count(list.length)}</span>
          </div>
          {list.length === 0 ? (
            <p className="notice info">
              <StateShape shape="info" />
              <span>{t.units.empty}</span>
            </p>
          ) : (
            // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a scrollable area must be reachable by keyboard (WCAG 2.1.1)
            <section className="table-wrap" aria-labelledby="units-list" tabIndex={0}>
              <table>
                <caption className="sr-only">{t.list.caption}</caption>
                <thead>
                  <tr>
                    <th scope="col">{t.list.tower}</th>
                    <th scope="col">{t.list.number}</th>
                    <th scope="col" className="num">
                      {t.list.coefficient}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((unit) => (
                    <tr key={unit.id} className="row-link">
                      <td>{unit.tower}</td>
                      <td>
                        <Link
                          to="/c/$communityId/unidades/$unitId"
                          params={{ communityId, unitId: unit.id }}
                          aria-label={t.list.open(unit.tower, unit.number)}
                        >
                          {unit.number}
                        </Link>
                      </td>
                      <td className="num">{withComma(unit.coefficient)} %</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}
        </div>
      </Slide>
    </>
  );
}

function TotalCard({
  communityId,
  coefficients,
  tolerance,
}: {
  communityId: string;
  coefficients: readonly string[];
  tolerance: string | null;
}) {
  const total = sumCoefficients(coefficients);
  if (total === null) {
    return (
      <p className="notice warn" role="alert">
        <StateShape shape="warn" />
        <span>{t.total.unreadable}</span>
      </p>
    );
  }
  const distance = distanceToHundred(total, tolerance);
  const shown = withComma(total);
  return (
    <section className="panel total" aria-labelledby={`total-${communityId}`}>
      <div className="panel-head">
        <h2 id={`total-${communityId}`}>{t.total.title}</h2>
      </div>
      <div className="total-figure">
        <p className="big">
          {shown}
          <small> %</small>
        </p>
        <p className="muted">
          {t.total.of(coefficients.length)}{" "}
          {tolerance !== null && t.total.tolerance(withComma(tolerance))}
        </p>
      </div>
      <div className="total-detail">
        <div className="meter" aria-hidden="true">
          <i style={{ width: barWidth(total) }} />
        </div>
        <div className="scale" aria-hidden="true">
          <span>{t.total.scaleStart}</span>
          <span>{t.total.scaleEnd}</span>
        </div>
        {distance !== null && distance.withinTolerance !== null && (
          <p className={`notice ${distance.withinTolerance ? "ok" : "warn"}`}>
            <StateShape shape={distance.withinTolerance ? "ok" : "warn"} />
            <span>
              <strong>
                {distance.withinTolerance ? t.total.withinTitle : t.total.outsideTitle}
              </strong>{" "}
              {distance.withinTolerance ? t.total.within : t.total.outside}{" "}
              {distance.gap !== "0.000000" &&
                (distance.below
                  ? t.total.below(withComma(distance.gap))
                  : t.total.above(withComma(distance.gap)))}
            </span>
          </p>
        )}
      </div>
    </section>
  );
}

function UploadCard({ communityId }: { communityId: string }) {
  const queryClient = useQueryClient();
  const input = useRef<HTMLButtonElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [missingFile, setMissingFile] = useState(false);
  // Bumped after a successful load so the file input empties.
  const [inputKey, setInputKey] = useState(0);
  const listKey = getListUnitsCommunitiesCommunityIdUnitsGetQueryKey(communityId);
  const load = useLoadUnitsCommunitiesCommunityIdUnitsPost({
    mutation: {
      // A 409 means another load or update holds the community, or the total would pass the
      // limit: either way the units probably changed, so the list is read again.
      onError: async (error) => {
        if (error instanceof ApiError && error.status === 409) {
          await queryClient.invalidateQueries({ queryKey: listKey });
        }
      },
      onSuccess: async () => {
        setFile(null);
        setInputKey((key) => key + 1);
        await queryClient.invalidateQueries({ queryKey: listKey });
      },
    },
  });
  const problem = load.isError ? describeLoadError(load.error) : null;
  const hasProblem = problem !== null || missingFile;

  return (
    <section className="panel" aria-labelledby="units-upload">
      <div className="panel-head">
        <h2 id="units-upload">{t.upload.title}</h2>
      </div>
      <p className="muted" id="units-help">
        {t.upload.help}
      </p>
      <form
        className="upload"
        onSubmit={(event) => {
          event.preventDefault();
          if (load.isPending) {
            return; // aria-disabled, not disabled: focus stays on the button
          }
          if (file === null) {
            setMissingFile(true);
            input.current?.focus();
            return;
          }
          load.mutate({ communityId, data: file });
        }}
      >
        <div className="field">
          {t.upload.file}
          <FileDrop
            label={t.upload.file}
            kind={CSV_FILE}
            zoneRef={input}
            resetKey={inputKey}
            disabled={load.isPending}
            describedBy={hasProblem ? "units-help units-problem" : "units-help"}
            onPick={() => {
              load.reset();
            }}
            onFiles={(files) => {
              setFile(files[0] ?? null);
              setMissingFile(false);
            }}
          />
        </div>
        <button type="submit" className="btn main" aria-disabled={load.isPending}>
          {load.isPending ? t.upload.submitting : t.upload.submit}
        </button>
      </form>
      {hasProblem && (
        <div className="notice bad" id="units-problem">
          <StateShape shape="bad" />
          <div>
            <p role="alert">{problem === null ? t.upload.noFile : problem.message}</p>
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
                {t.units.signIn}
              </Link>
            )}
          </div>
        </div>
      )}
      <div aria-live="polite">
        {load.isSuccess && (
          <div className="notice ok">
            <StateShape shape="ok" />
            <div>
              <p>
                <strong>{t.upload.done}.</strong>{" "}
                {load.data.units_created > 0
                  ? t.upload.created(load.data.units_created)
                  : t.upload.nothingNew}{" "}
                {t.upload.newTotal(withComma(load.data.total_coefficient))}
              </p>
              {load.data.skipped.length > 0 && (
                <>
                  <p>{t.upload.skipped(load.data.skipped.length)}</p>
                  <ul className="row-errors">
                    {load.data.skipped.map((row) => (
                      <li key={`${String(row.line)}-${row.tower}-${row.number}`}>
                        {t.upload.skippedRow(row.line, row.tower, row.number)}{" "}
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
        )}
      </div>
    </section>
  );
}
