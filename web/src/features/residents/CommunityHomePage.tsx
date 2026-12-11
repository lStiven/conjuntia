import { Link, useParams } from "@tanstack/react-router";
import { useGetCommunityCommunitiesCommunityIdGet } from "../../api/generated/communities/communities";
import { useMyStandingCommunitiesCommunityIdMeGet } from "../../api/generated/residents/residents";
import { StateShape } from "../../components/shapes";
import "./residents.css";
import { visibleSections } from "./sections";
import { texts } from "./texts";

/**
 * The start of a community: the sections this person can enter. A section whose screen does
 * not exist yet is dimmed and labelled "Próximo", in development only (design system rule).
 */
export function CommunityHomePage() {
  const { communityId } = useParams({ from: "/c/$communityId/" });
  const community = useGetCommunityCommunitiesCommunityIdGet(communityId);
  const standing = useMyStandingCommunitiesCommunityIdMeGet(communityId);
  if (!community.isSuccess || !standing.isSuccess) {
    return null; // the shell shows loading and failures; it renders this page only when both are in
  }
  const sections = visibleSections(standing.data, import.meta.env.DEV);

  return (
    <section className="community-home">
      <h1>{community.data.name}</h1>
      {standing.data.is_platform_administrator && (
        <p className="state-tag ok">
          <StateShape shape="ok" />
          {texts.home.platformAdministrator}
        </p>
      )}
      {sections.length === 0 ? (
        <p className="notice info">
          <StateShape shape="info" />
          <span>{texts.home.nothingYet}</span>
        </p>
      ) : (
        <ul className="section-grid">
          {sections.map((section) => (
            <li key={section.id} className="card section-card" data-ready={section.ready}>
              <h2>
                {section.to === undefined ? (
                  section.label
                ) : (
                  <Link to={section.to} params={{ communityId }}>
                    {section.label}
                  </Link>
                )}
              </h2>
              <p>{section.hint}</p>
              {!section.ready && (
                <p className="state-tag">
                  <StateShape shape="pending" />
                  {texts.home.comingSoon}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
