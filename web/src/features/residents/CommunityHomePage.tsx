import { useParams } from "@tanstack/react-router";
import { useState } from "react";
import { useGetCommunityCommunitiesCommunityIdGet } from "../../api/generated/communities/communities";
import type { MyStanding } from "../../api/generated/model";
import { useMyStandingCommunitiesCommunityIdMeGet } from "../../api/generated/residents/residents";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { PreviewCardView, SUMMARY_CARDS, previewTexts } from "../preview";
import { AdminSummary, MattersSkeleton } from "../summary";
import "./residents.css";
import { titular } from "./sections";
import { texts } from "./texts";

/**
 * The start loading (design roadmap 2.6): the header and the raised card of the administrator's
 * summary, in their own classes, so the title and the rows sit where the loaded ones will. Who
 * the person is arrives with this same answer, so the other starts share this shape.
 */
export function CommunityHomeSkeleton({ label }: { label: string }) {
  return (
    <SkeletonStatus label={label} className="community-home preview">
      <header className="summary-head" aria-hidden="true">
        <h1>
          <Skeleton className="skeleton-line" width="min(16rem, 60vw)" />
        </h1>
        <p>
          <Skeleton className="skeleton-line" width="min(26rem, 75vw)" />
        </p>
      </header>
      <MattersSkeleton />
    </SkeletonStatus>
  );
}

/**
 * The start of a community. Whoever administers it gets the summary of what waits on them, with
 * real data (mockup "MC · 9"); a resident and the rest of the staff keep the example cards until
 * their own stage brings their screens.
 */
export function CommunityHomePage() {
  const { communityId } = useParams({ from: "/c/$communityId/" });
  const community = useGetCommunityCommunitiesCommunityIdGet(communityId);
  const standing = useMyStandingCommunitiesCommunityIdMeGet(communityId);
  // Read once when the screen opens, so a re-render never changes the date under the reader.
  const [now] = useState(() => new Date());
  if (!community.isSuccess || !standing.isSuccess) {
    return null; // the shell shows loading and failures; it renders this page only when both are in
  }
  const { permissions, relations } = standing.data;
  const administers =
    permissions.includes("units.manage") || permissions.includes("community.configure");
  const written = texts.home.today(now);
  const today = written.charAt(0).toLocaleUpperCase("es-CO") + written.slice(1);

  return (
    <section className="community-home preview">
      {administers ? (
        <AdminSummary
          key={communityId}
          communityId={communityId}
          standing={standing.data}
          now={now}
          today={today}
          samples={<SampleCards standing={standing.data} />}
        />
      ) : (
        <>
          <header className="preview-head">
            <div>
              <h1>{community.data.name}</h1>
              <p>
                {today}.{" "}
                {permissions.length > 0
                  ? texts.home.staffLead
                  : relations.length > 0 && texts.home.residentLead}
              </p>
            </div>
          </header>
          {permissions.length === 0 && relations.length === 0 ? (
            <p className="notice info">
              <StateShape shape="info" />
              <span>{texts.home.nothingYet}</span>
            </p>
          ) : (
            <>
              <SampleCards standing={standing.data} />
              <p className="summary-foot">{previewTexts.sampleNote}</p>
            </>
          )}
        </>
      )}
      <details className="who-sees">
        <summary>{texts.home.whoSees.title}</summary>
        <ul>
          {texts.home.whoSees.rows.map((row) => (
            <li key={row}>{row}</li>
          ))}
        </ul>
      </details>
    </section>
  );
}

/** The example cards of what is not connected yet, by what the person will see. */
function SampleCards({ standing }: { standing: MyStanding }) {
  const { permissions, relations } = standing;
  const resident = relations.length > 0;
  return (
    <div className="preview-grid">
      {permissions.includes("units.manage") && (
        <PreviewCardView card={SUMMARY_CARDS.account} sample />
      )}
      {permissions.length > 0 && <PreviewCardView card={SUMMARY_CARDS.events} sample />}
      {permissions.includes("gatehouse.operate") && (
        <PreviewCardView card={SUMMARY_CARDS.gate} sample />
      )}
      {resident && <PreviewCardView card={SUMMARY_CARDS.today} sample />}
      {resident && <PreviewCardView card={SUMMARY_CARDS.guests} sample />}
      {/* Only an owner or tenant sees their unit's account status (account_status rules). */}
      {titular(standing) && <PreviewCardView card={SUMMARY_CARDS.myAccount} sample />}
    </div>
  );
}
