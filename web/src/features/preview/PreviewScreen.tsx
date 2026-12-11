import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { StateShape } from "../../components/shapes";
import { PreviewCardView } from "./PreviewCard";
import "./preview.css";
import { texts } from "./texts";
import type { PreviewScreenData } from "./types";

/**
 * A section that is not connected yet, drawn whole with example data under a banner that says
 * so and when the real screen comes. Its buttons are disabled; it never calls the backend.
 */
export function PreviewScreen({ screen }: { screen: PreviewScreenData }) {
  const heading = usePageHeading(screen.title);
  return (
    <div className="preview">
      <header className="preview-head">
        <div>
          <h1 ref={heading} tabIndex={-1}>
            {screen.title}
          </h1>
          <p>{screen.intro}</p>
        </div>
        {screen.actions !== undefined && (
          <div className="preview-actions">
            {screen.actions.map((action, index) => (
              <button
                key={action}
                type="button"
                className={index === 0 ? "btn main" : "btn"}
                disabled
                title={texts.disabledAction}
              >
                {action}
              </button>
            ))}
          </div>
        )}
      </header>
      <p className="notice preview-banner" role="note">
        <StateShape shape="pending" />
        <span>
          <strong>{texts.banner.title}</strong> {texts.banner.body} {screen.when}
        </span>
      </p>
      <div className="preview-grid">
        {screen.cards.map((card) => (
          <PreviewCardView key={card.title} card={card} />
        ))}
      </div>
    </div>
  );
}
