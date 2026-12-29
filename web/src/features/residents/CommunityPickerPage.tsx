import { Link } from "@tanstack/react-router";
import { ApiError } from "../../api/client";
import { useMeIdentityMeGet } from "../../api/generated/identity/identity";
import { useMyCommunitiesMeCommunitiesGet } from "../../api/generated/residents/residents";
import { StateShape } from "../../components/shapes";
import { Landscape } from "../../components/landscape/Landscape";
import { SiteHeader } from "../../components/site-header/SiteHeader";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { SignOutButton } from "../identity/SignOutButton";
import { lastCommunity } from "./lastCommunity";
import "./residents.css";
import { texts } from "./texts";

/**
 * Where a person lands after signing in: the communities they belong to.
 * One tap enters. It never jumps in by itself: a former tenant keeps the community's name in
 * this list while entering answers 404, and a jump would bounce them back here forever.
 */
export function CommunityPickerPage() {
  const account = useMeIdentityMeGet();
  const communities = useMyCommunitiesMeCommunitiesGet();
  const list = communities.data?.communities;
  // Offered only when it is one of this person's own communities (design roadmap 2.2).
  const remembered = lastCommunity();

  // The client already renewed the token once: a 401 that reaches here is a finished session.
  const sessionEnded = [account.error, communities.error].some(
    (error) => error instanceof ApiError && error.status === 401,
  );
  const failed = !sessionEnded && (communities.isError || account.isError);
  // Both answers are drawn at once (design roadmap 2.6): the platform's block arrives with the
  // account and the list with the communities, so showing either alone moves the other.
  const loading = !sessionEnded && !failed && (communities.isPending || account.isPending);
  const platform = !loading && account.data?.is_platform_administrator === true;
  const shown = loading ? undefined : list;
  const last = shown?.find((entry) => entry.community_id === remembered);
  const firstName = account.data?.full_name.split(" ")[0] ?? account.data?.full_name;

  return (
    <>
      <Landscape />
      <SiteHeader />
      <main className="picker">
        <h1 className="scene-title">
          {firstName === undefined ? texts.picker.title : texts.picker.greeting(firstName)}
        </h1>
        <div className="picker-card">
          {platform && (
            <p className="state-tag ok">
              <StateShape shape="ok" />
              {texts.picker.platformAdministrator}
            </p>
          )}
          {platform && (
            <div className="picker-actions">
              <Link to="/plataforma" className="btn main" aria-describedby="platform-panel-hint">
                {texts.picker.platformPanel}
              </Link>
              <p id="platform-panel-hint" className="picker-hint">
                {texts.picker.platformPanelHint}
              </p>
            </div>
          )}
          {loading && (
            // The list's own title, hint and rows (design roadmap 2.6), and the place of
            // "Entrar al último conjunto" when this device remembers one, so nothing moves when
            // the list arrives.
            <SkeletonStatus label={texts.picker.loading} className="skeleton-contents">
              {remembered !== null && (
                <div className="picker-actions" aria-hidden="true">
                  <Skeleton className="btn main picker-skeleton-button" width="min(15rem, 100%)" />
                  <p className="picker-hint">
                    <Skeleton className="skeleton-line" width="min(20rem, 100%)" />
                  </p>
                </div>
              )}
              <div aria-hidden="true">
                <h2 className="picker-subtitle">{texts.picker.yours}</h2>
                <p className="picker-hint">{texts.picker.yoursHint}</p>
                <div className="picker-list">
                  {Array.from({ length: 2 }, (_, index) => (
                    <Skeleton key={index} className="picker-skeleton" />
                  ))}
                </div>
              </div>
            </SkeletonStatus>
          )}
          {sessionEnded && (
            <>
              <p className="notice warn" role="alert">
                <StateShape shape="warn" />
                <span>{texts.picker.sessionEnded}</span>
              </p>
              <div className="picker-actions">
                <Link to="/ingresar" className="btn main">
                  {texts.picker.signIn}
                </Link>
              </div>
            </>
          )}
          {failed && (
            <>
              <p className="notice warn" role="alert">
                <StateShape shape="warn" />
                <span>{texts.picker.loadFailed}</span>
              </p>
              <div className="picker-actions">
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    void communities.refetch();
                    void account.refetch();
                  }}
                >
                  {texts.picker.retry}
                </button>
              </div>
            </>
          )}
          {shown !== undefined && shown.length === 0 && (
            <p className="notice info">
              <StateShape shape="info" />
              <span>
                {account.data?.is_platform_administrator === true
                  ? texts.picker.emptyPlatform
                  : texts.picker.empty}
              </span>
            </p>
          )}
          {last !== undefined && (
            <div className="picker-actions">
              <Link
                to="/c/$communityId"
                params={{ communityId: last.community_id }}
                className="btn main"
                aria-describedby="picker-last-hint"
              >
                {texts.picker.enterLast}
              </Link>
              <p id="picker-last-hint" className="picker-hint">
                {texts.picker.enterLastHint(last.name)}
              </p>
            </div>
          )}
          {shown !== undefined && shown.length > 0 && (
            <nav aria-labelledby="picker-yours">
              <h2 id="picker-yours" className="picker-subtitle">
                {texts.picker.yours}
              </h2>
              <p className="picker-hint">{texts.picker.yoursHint}</p>
              <ul className="picker-list">
                {shown.map((community) => (
                  <li key={community.community_id}>
                    <Link
                      to="/c/$communityId"
                      params={{ communityId: community.community_id }}
                      className="picker-item"
                    >
                      {community.name}
                      <svg viewBox="0 0 24 24" aria-hidden="true">
                        <path d="M9 5l7 7-7 7" />
                      </svg>
                    </Link>
                  </li>
                ))}
              </ul>
            </nav>
          )}
          <div className="picker-actions">
            <SignOutButton />
          </div>
        </div>
      </main>
    </>
  );
}
