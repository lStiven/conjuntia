import { useParams } from "@tanstack/react-router";
import { useState } from "react";
import { useGetCommunityCommunitiesCommunityIdGet } from "../../api/generated/communities/communities";
import { useMyStandingCommunitiesCommunityIdMeGet } from "../../api/generated/residents/residents";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { UnitsSummaryCard } from "../communities";
import { PreviewCardView, SUMMARY_CARDS, previewTexts } from "../preview";
import "./residents.css";
import { titular } from "./sections";
import { texts } from "./texts";

const HOME_SKELETON_CARDS = [
  { id: "first", span: "wide" },
  { id: "second", span: "narrow" },
  { id: "third", span: "narrow" },
  { id: "fourth", span: "wide" },
] as const;

/**
 * The start loading (design roadmap 2.6): the page's own header and grid classes, so the title,
 * the lead and the cards sit where the loaded ones will. Each card has the real card's padding,
 * head row and a body of list rows, the shape most summary cards take.
 */
export function CommunityHomeSkeleton({ label }: { label: string }) {
  return (
    <SkeletonStatus label={label} className="community-home preview">
      <header className="preview-head" aria-hidden="true">
        <div>
          <h1>
            <Skeleton className="skeleton-line" width="min(16rem, 60vw)" />
          </h1>
          <p>
            <Skeleton className="skeleton-line" width="min(26rem, 75vw)" />
          </p>
        </div>
      </header>
      {/* The loaded start's own rhythm: a wide card beside a narrow one, row after row. Widths are
          lengths, capped by the viewport, because these wrappers shrink to their content, where a
          percentage is 0 and a plain length would widen a phone's page. */}
      <div className="preview-grid" aria-hidden="true">
        {HOME_SKELETON_CARDS.map(({ id, span }) => (
          <div key={id} className={`card preview-card span-${span}`}>
            <div className="preview-card-head">
              <h2>
                <Skeleton className="skeleton-line" width="9rem" />
              </h2>
            </div>
            <ul className="preview-rows">
              {Array.from({ length: 3 }, (_row, row) => (
                <li key={row}>
                  <div>
                    <strong>
                      <Skeleton className="skeleton-line" width="min(13rem, 55vw)" />
                    </strong>
                    <span className="muted">
                      <Skeleton className="skeleton-line" width="9rem" />
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </SkeletonStatus>
  );
}

/**
 * The start of a community, the mockup's "Resumen": what asks for attention first. Cards with
 * real data come from the backend; the ones whose section is not connected yet show example
 * data under an "Ejemplo" tag (decided 2026-12-11), so a client sees the whole product.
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
  const { permissions, relations, is_platform_administrator, person_id } = standing.data;
  const staff = permissions.length > 0;
  const resident = relations.length > 0;
  const today = texts.home.today(now);

  return (
    <section className="community-home preview">
      <header className="preview-head">
        <div>
          <h1>{community.data.name}</h1>
          <p>
            {today.charAt(0).toLocaleUpperCase("es-CO") + today.slice(1)}.{" "}
            {staff ? texts.home.adminLead : resident && texts.home.residentLead}
          </p>
        </div>
        {/* How this person stands in this community, not in the platform. */}
        {(person_id === null && is_platform_administrator) ||
        permissions.includes("community.configure") ? (
          <p className="state-tag ok">
            <StateShape shape="ok" />
            {person_id === null ? texts.home.asPlatform : texts.home.administrator}
          </p>
        ) : null}
      </header>
      {!staff && !resident ? (
        <p className="notice info">
          <StateShape shape="info" />
          <span>{texts.home.nothingYet}</span>
        </p>
      ) : (
        <>
          <div className="preview-grid">
            {/* What waits on the whole administration: for whoever configures the community. */}
            {permissions.includes("community.configure") && (
              <PreviewCardView card={SUMMARY_CARDS.todo} sample />
            )}
            {permissions.includes("units.manage") && (
              <UnitsSummaryCard
                communityId={communityId}
                mayReadRules={permissions.includes("community.configure")}
              />
            )}
            {permissions.includes("units.manage") && (
              <PreviewCardView card={SUMMARY_CARDS.account} sample />
            )}
            {staff && <PreviewCardView card={SUMMARY_CARDS.events} sample />}
            {permissions.includes("gatehouse.operate") && (
              <PreviewCardView card={SUMMARY_CARDS.gate} sample />
            )}
            {resident && <PreviewCardView card={SUMMARY_CARDS.today} sample />}
            {resident && <PreviewCardView card={SUMMARY_CARDS.guests} sample />}
            {/* Only an owner or tenant sees their unit's account status (account_status rules). */}
            {titular(standing.data) && <PreviewCardView card={SUMMARY_CARDS.myAccount} sample />}
          </div>
          <p className="summary-foot">{previewTexts.sampleNote}</p>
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
