import { useParams } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { useGetCommunityCommunitiesCommunityIdGet } from "../../api/generated/communities/communities";
import type { MyStanding } from "../../api/generated/model";
import { useMyStandingCommunitiesCommunityIdMeGet } from "../../api/generated/residents/residents";
import { Deck, Slide } from "../../components/deck/Deck";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonLines, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { PreviewCardView, SUMMARY_CARDS, previewTexts } from "../preview";
import {
  AdminSummary,
  AtHandSkeleton,
  MattersSkeleton,
  lastStart,
  rememberStart,
} from "../summary";
import "./residents.css";
import { texts } from "./texts";

/**
 * The start loading (design roadmap 2.6), in the loaded cards' own classes, so nothing moves
 * when they arrive. Who the person is comes in this same answer, so it draws what this device
 * showed the last time.
 */
export function CommunityHomeSkeleton({
  label,
  communityId,
}: {
  label: string;
  communityId: string;
}) {
  const { kind, count } = lastStart(communityId);
  return (
    <SkeletonStatus label={label} className="community-home preview">
      <header className="summary-head" aria-hidden="true">
        <h1 className="scene-title">
          <Skeleton className="skeleton-line" width="min(16rem, 60vw)" />
        </h1>
        <p>
          <Skeleton className="skeleton-line" width="min(26rem, 75vw)" />
        </p>
      </header>
      {kind === "matters" ? (
        <>
          <MattersSkeleton count={count} />
          <AtHandSkeleton />
        </>
      ) : (
        <CardsSkeleton count={count} />
      )}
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

  const whoSees = (
    <details className="who-sees">
      <summary>{texts.home.whoSees.title}</summary>
      <ul>
        {texts.home.whoSees.rows.map((row) => (
          <li key={row}>{row}</li>
        ))}
      </ul>
    </details>
  );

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
          whoSees={whoSees}
        />
      ) : (
        <>
          <header className="summary-head">
            <h1 className="scene-title">{community.data.name}</h1>
            <p>
              <span className="summary-day">{today}. </span>
              {permissions.length > 0
                ? texts.home.staffLead
                : relations.length > 0 && texts.home.residentLead}
            </p>
          </header>
          {permissions.length === 0 && relations.length === 0 ? (
            <p className="notice info">
              <StateShape shape="info" />
              <span>{texts.home.nothingYet}</span>
            </p>
          ) : (
            <>
              <SampleCards standing={standing.data} grouped />
              <p className="summary-foot">{previewTexts.sampleNote}</p>
            </>
          )}
        </>
      )}
      {!administers && whoSees}
    </section>
  );
}

function CardsSkeleton({ count }: { count: number }) {
  const span = count > 1 ? "span-half" : "span-full";
  return (
    <div className="preview-grid" aria-hidden="true">
      <Deck label={previewTexts.cards} by="peek" waiting>
        {Array.from({ length: count }, (_, card) => (
          <section
            key={card}
            className={`card preview-card ${span}`}
            data-slide={(card + 1).toString()}
          >
            <h2>
              <Skeleton className="skeleton-line" width="min(12rem, 60%)" />
            </h2>
            <SkeletonLines lines={4} />
          </section>
        ))}
      </Deck>
    </div>
  );
}

/** The example cards of what is not connected yet, by what the person will see. */
function SampleCards({
  standing,
  grouped = false,
}: {
  standing: MyStanding;
  /** Side by side on a phone; not inside a card that already is one of a row. */
  grouped?: boolean;
}) {
  const { permissions, relations } = standing;
  const cards = [
    ...(permissions.includes("units.manage") ? [SUMMARY_CARDS.account] : []),
    ...(permissions.length > 0 ? [SUMMARY_CARDS.events] : []),
    ...(permissions.includes("gatehouse.operate") ? [SUMMARY_CARDS.gate] : []),
    ...(relations.length > 0 ? [SUMMARY_CARDS.today] : []),
  ];
  const { communityId } = useParams({ from: "/c/$communityId/" });
  const count = cards.length;
  useEffect(() => {
    if (grouped) {
      rememberStart(communityId, { kind: "cards", count });
    }
  }, [communityId, grouped, count]);
  return (
    <div className="preview-grid">
      {grouped ? (
        <Deck label={previewTexts.cards} by="peek">
          {cards.map((card) => (
            <Slide key={card.title} name={card.title}>
              <PreviewCardView card={card} sample />
            </Slide>
          ))}
        </Deck>
      ) : (
        cards.map((card) => <PreviewCardView key={card.title} card={card} sample />)
      )}
    </div>
  );
}
