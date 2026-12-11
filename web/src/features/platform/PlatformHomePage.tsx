import { PLATFORM_SUMMARY_CARDS, PreviewCardView, previewTexts } from "../preview";
import { texts } from "./texts";

/**
 * The start of the platform panel. No endpoint gives platform-wide figures yet, so every card
 * shows example data under its "Ejemplo" tag (decided 2026-12-11).
 */
export function PlatformHomePage() {
  const cards = PLATFORM_SUMMARY_CARDS;
  return (
    <section className="community-home preview">
      <header className="preview-head">
        <div>
          <h1>{texts.home.title}</h1>
          <p>{texts.home.intro}</p>
        </div>
      </header>
      <div className="preview-grid">
        <PreviewCardView card={cards.communities} sample />
        <PreviewCardView card={cards.admins} sample />
        <PreviewCardView card={cards.invitations} sample />
        <PreviewCardView card={cards.recent} sample />
      </div>
      <p className="summary-foot">{previewTexts.sampleNote}</p>
    </section>
  );
}
