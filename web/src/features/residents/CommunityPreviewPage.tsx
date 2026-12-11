import { Link, useParams } from "@tanstack/react-router";
import { useMyStandingCommunitiesCommunityIdMeGet } from "../../api/generated/residents/residents";
import { StateShape } from "../../components/shapes";
import { COMMUNITY_PREVIEWS, PreviewScreen } from "../preview";
import { visiblePreview } from "./sections";
import { texts } from "./texts";

/**
 * A community section that is not connected yet (`/c/$communityId/$section`): its preview with
 * example data. Only the previews of the sections this person sees in the menu open; any other
 * path is "not found". It never calls the backend beyond what the shell already loaded.
 */
export function CommunityPreviewPage() {
  const { communityId, section } = useParams({ from: "/c/$communityId/$section" });
  const standing = useMyStandingCommunitiesCommunityIdMeGet(communityId);
  if (!standing.isSuccess) {
    return null; // the shell shows loading and failures
  }
  const slug = visiblePreview(standing.data, section);
  if (slug === null) {
    return (
      <>
        <p className="notice warn" role="alert">
          <StateShape shape="warn" />
          <span>{texts.preview.notFound}</span>
        </p>
        <div className="picker-actions">
          <Link to="/c/$communityId" params={{ communityId }} className="btn main">
            {texts.preview.back}
          </Link>
        </div>
      </>
    );
  }
  return <PreviewScreen key={slug} screen={COMMUNITY_PREVIEWS[slug]} />;
}
