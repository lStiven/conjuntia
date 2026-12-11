import { useParams } from "@tanstack/react-router";
import { useState } from "react";
import { useGetCommunityCommunitiesCommunityIdGet } from "../../api/generated/communities/communities";
import { useMyStandingCommunitiesCommunityIdMeGet } from "../../api/generated/residents/residents";
import { StateShape } from "../../components/shapes";
import { UnitsSummaryCard } from "../communities";
import { PreviewCardView, SUMMARY_CARDS, previewTexts } from "../preview";
import "./residents.css";
import { titular } from "./sections";
import { texts } from "./texts";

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
    </section>
  );
}
