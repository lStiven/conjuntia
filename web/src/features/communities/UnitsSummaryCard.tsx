import { Link } from "@tanstack/react-router";
import { useId } from "react";
import { ApiError } from "../../api/client";
import {
  useGetRulesCommunitiesCommunityIdRulesGet,
  useListUnitsCommunitiesCommunityIdUnitsGet,
} from "../../api/generated/communities/communities";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { barWidth, distanceToHundred, sumCoefficients, withComma } from "./coefficient";
import { texts } from "./texts";

const t = texts.summary;

/**
 * The real "Total cargado" card of the community's summary: the exact sum of the coefficients
 * the backend holds, against 100 % and, for whoever may read the rules, the tolerance. It uses
 * the same queries as the units screen, so opening that screen reuses the cache.
 */
export function UnitsSummaryCard({
  communityId,
  mayReadRules,
}: {
  communityId: string;
  mayReadRules: boolean;
}) {
  const titleId = useId();
  const units = useListUnitsCommunitiesCommunityIdUnitsGet(communityId);
  const rules = useGetRulesCommunitiesCommunityIdRulesGet(communityId, {
    query: { enabled: mayReadRules },
  });
  const status = units.error instanceof ApiError ? units.error.status : null;
  // Not theirs to see, or gone: the card is simply not shown (the shell handles 401 and 404).
  if (status === 403 || status === 404) {
    return null;
  }

  return (
    <section className="card preview-card real-card span-narrow" aria-labelledby={titleId}>
      <div className="preview-card-head">
        <h2 id={titleId}>{t.title}</h2>
        {units.isSuccess && units.data.length > 0 && (
          <Link to="/c/$communityId/unidades" params={{ communityId }} className="card-link">
            {t.open}
          </Link>
        )}
      </div>
      {units.isPending && (
        // The loaded total's own blocks (design roadmap 2.6): the figure, the count line, the
        // meter and, for whoever reads the tolerance, the verdict's notice, each as tall as
        // the real one, so the card does not grow when the total arrives.
        <SkeletonStatus label={t.loading} className="preview-stat">
          <p className="mid" aria-hidden="true">
            <Skeleton className="skeleton-line" width="55%" />
          </p>
          <p className="muted" aria-hidden="true">
            <Skeleton className="skeleton-line" width="80%" />
          </p>
          <div className="meter" aria-hidden="true" />
          {mayReadRules && (
            <p className="notice" aria-hidden="true">
              <span className="skeleton-lines">
                <Skeleton className="skeleton-line" />
                <Skeleton className="skeleton-line" width="62%" />
              </span>
            </p>
          )}
        </SkeletonStatus>
      )}
      {units.isError && (
        <>
          <p className="notice warn" role="alert">
            <StateShape shape="warn" />
            <span>{t.failed}</span>
          </p>
          <div>
            <button type="button" className="btn sm" onClick={() => void units.refetch()}>
              {t.retry}
            </button>
          </div>
        </>
      )}
      {units.isSuccess &&
        (units.data.length === 0 ? (
          <>
            <p className="notice info">
              <StateShape shape="info" />
              <span>{t.empty}</span>
            </p>
            <div>
              <Link to="/c/$communityId/unidades" params={{ communityId }} className="btn sm main">
                {t.load}
              </Link>
            </div>
          </>
        ) : (
          <Total
            coefficients={units.data.map((unit) => unit.coefficient)}
            tolerance={rules.isSuccess ? rules.data.coefficient_tolerance : null}
          />
        ))}
    </section>
  );
}

function Total({
  coefficients,
  tolerance,
}: {
  coefficients: readonly string[];
  tolerance: string | null;
}) {
  const total = sumCoefficients(coefficients);
  const distance = total === null ? null : distanceToHundred(total, tolerance);
  if (total === null || distance === null) {
    return (
      <p className="notice warn" role="alert">
        <StateShape shape="warn" />
        <span>{texts.total.unreadable}</span>
      </p>
    );
  }
  return (
    <div className="preview-stat">
      <p className="mid">
        {withComma(total)}
        <small> %</small>
      </p>
      <p className="muted">
        {t.units(coefficients.length)} {tolerance !== null && t.tolerance(withComma(tolerance))}
      </p>
      <div className="meter" aria-hidden="true">
        <i style={{ width: barWidth(total) }} />
      </div>
      {distance.withinTolerance !== null && (
        <p className={`notice ${distance.withinTolerance ? "ok" : "warn"}`}>
          <StateShape shape={distance.withinTolerance ? "ok" : "warn"} />
          <span>
            <strong>{distance.withinTolerance ? t.within : t.outside}</strong>{" "}
            {distance.withinTolerance ? t.withinText : t.outsideText}
          </span>
        </p>
      )}
    </div>
  );
}
