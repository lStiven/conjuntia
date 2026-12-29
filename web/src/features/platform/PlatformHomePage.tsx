import { Deck, Slide } from "../../components/deck/Deck";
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
      <header className="summary-head">
        <h1 className="scene-title">{texts.home.title}</h1>
        <p>{texts.home.intro}</p>
      </header>
      <div className="preview-grid">
        <Deck label={previewTexts.cards} by="peek">
          {[cards.communities, cards.admins, cards.invitations, cards.recent].map((card) => (
            <Slide key={card.title} name={card.title}>
              <PreviewCardView card={card} sample />
            </Slide>
          ))}
        </Deck>
      </div>
      <p className="summary-foot">{previewTexts.sampleNote}</p>
    </section>
  );
}
