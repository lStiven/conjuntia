import { Link, useParams } from "@tanstack/react-router";
import { StateShape } from "../../components/shapes";
import { PLATFORM_PREVIEWS, PreviewScreen } from "../preview";
import { platformPreview } from "./sections";
import { texts } from "./texts";

/** A platform section that is not connected yet (`/plataforma/$section`), with example data. */
export function PlatformPreviewPage() {
  const { section } = useParams({ from: "/plataforma/$section" });
  const slug = platformPreview(section);
  if (slug === null) {
    return (
      <>
        <p className="notice warn" role="alert">
          <StateShape shape="warn" />
          <span>{texts.shell.notFound}</span>
        </p>
        <div className="picker-actions">
          <Link to="/plataforma" className="btn main">
            {texts.home.back}
          </Link>
        </div>
      </>
    );
  }
  return <PreviewScreen key={slug} screen={PLATFORM_PREVIEWS[slug]} />;
}
