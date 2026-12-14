import { Link } from "@tanstack/react-router";
import { ApiError } from "../../api/client";
import { useListCommunitiesCommunitiesGet } from "../../api/generated/communities/communities";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus, SkeletonTable } from "../../components/skeleton/Skeleton";
import "./platform.css";
import { texts } from "./texts";

const t = texts.list;

const CREATED = new Intl.DateTimeFormat("es-CO", {
  dateStyle: "medium",
  timeZone: "America/Bogota",
});

/** Every community of the platform (`GET /communities`, platform administrators only). */
export function CommunitiesListPage() {
  const heading = usePageHeading(t.title);
  const communities = useListCommunitiesCommunitiesGet();

  return (
    <div className="onboard">
      <header className="onboard-head">
        <h1 ref={heading} tabIndex={-1}>
          {t.title}
        </h1>
        <p>{t.intro}</p>
      </header>
      {communities.isPending && (
        // The real card, title and table header; only what the data fills is grey.
        <SkeletonStatus label={t.loading}>
          <section className="card list-card" aria-hidden="true">
            <div className="list-head">
              <h2>{t.heading}</h2>
              <span className="hint">
                <Skeleton className="skeleton-line" width="84px" />
              </span>
            </div>
            <SkeletonTable
              wrapClassName="list-scroll"
              columns={[
                { label: t.name },
                { label: t.nit },
                { label: t.city },
                { label: t.created },
              ]}
            />
          </section>
        </SkeletonStatus>
      )}
      {communities.isError && <Failure error={communities.error} onRetry={communities.refetch} />}
      {communities.isSuccess && (
        <section className="card list-card" aria-labelledby="communities-list">
          <div className="list-head">
            <h2 id="communities-list">{t.heading}</h2>
            <span className="hint">{t.count(communities.data.communities.length)}</span>
          </div>
          {communities.data.communities.length === 0 ? (
            <>
              <p className="notice info">
                <StateShape shape="info" />
                <span>{t.empty}</span>
              </p>
              <div className="picker-actions">
                <Link to="/plataforma/crear" className="btn main">
                  {t.create}
                </Link>
              </div>
            </>
          ) : (
            // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a scrollable area must be reachable by keyboard (WCAG 2.1.1)
            <section className="list-scroll" aria-labelledby="communities-list" tabIndex={0}>
              <table>
                <caption className="sr-only">{t.caption}</caption>
                <thead>
                  <tr>
                    <th scope="col">{t.name}</th>
                    <th scope="col">{t.nit}</th>
                    <th scope="col">{t.city}</th>
                    <th scope="col">{t.created}</th>
                  </tr>
                </thead>
                <tbody>
                  {communities.data.communities.map((community) => (
                    <tr key={community.id}>
                      <th scope="row">{community.name}</th>
                      <td>{community.nit}</td>
                      <td>{community.city}</td>
                      <td>{CREATED.format(new Date(community.created_at))}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}
        </section>
      )}
    </div>
  );
}

function Failure({ error, onRetry }: { error: unknown; onRetry: () => unknown }) {
  const status = error instanceof ApiError ? error.status : null;
  const message = status === 401 ? t.sessionEnded : status === 403 ? t.forbidden : t.loadFailed;
  return (
    <>
      <p className="notice warn" role="alert">
        <StateShape shape="warn" />
        <span>{message}</span>
      </p>
      <div className="picker-actions">
        {status === 401 ? (
          <Link to="/ingresar" className="btn main">
            {t.signIn}
          </Link>
        ) : (
          status !== 403 && (
            <button type="button" className="btn" onClick={() => void onRetry()}>
              {t.retry}
            </button>
          )
        )}
      </div>
    </>
  );
}
