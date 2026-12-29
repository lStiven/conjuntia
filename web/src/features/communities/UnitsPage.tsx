import type { UseQueryResult } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { ApiError } from "../../api/client";
import {
  useGetRulesCommunitiesCommunityIdRulesGet,
  useListUnitsCommunitiesCommunityIdUnitsGet,
} from "../../api/generated/communities/communities";
import { useMyStandingCommunitiesCommunityIdMeGet } from "../../api/generated/residents/residents";
import type { UnitResponse } from "../../api/generated/model";
import { Deck, Slide } from "../../components/deck/Deck";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus, SkeletonTable } from "../../components/skeleton/Skeleton";
import { barWidth, distanceToHundred, sumCoefficients, withComma } from "./coefficient";
import "./communities.css";
import { texts } from "./texts";
import { LoadCard, UpdateCard } from "./UnitsFiles";
import { UnitsList } from "./UnitsList";

const t = texts;

/**
 * The community's units: the total loaded against 100 %, the list, and the CSVs that create
 * units and change their coefficients. Every number is the backend's decimal string; the total is summed exactly (no floats)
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
  const hasUnits = units.isSuccess && units.data.length > 0;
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
            <LoadCard key={communityId} communityId={communityId} hasUnits={hasUnits} />
          </Slide>
        )}
        {hasUnits && (
          <Slide name={t.units.tabs.update}>
            <UpdateCard key={communityId} communityId={communityId} />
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
            <div className="unit-filter">
              {[t.list.tower, t.list.number].map((label) => (
                <div key={label} className="field">
                  {label}
                  <Skeleton height="48px" />
                </div>
              ))}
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
        <UnitsList key={communityId} communityId={communityId} units={list} />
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
