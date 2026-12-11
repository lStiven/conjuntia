import { StateShape } from "../../components/shapes";
import { visiblePlatformSections } from "./sections";
import { texts } from "./texts";

/** The start of the platform panel: what can be done here, the unfinished ones marked as coming. */
export function PlatformHomePage() {
  const sections = visiblePlatformSections(import.meta.env.DEV);
  return (
    <section className="community-home">
      <h1>{texts.home.title}</h1>
      <p className="muted-lead">{texts.home.intro}</p>
      {sections.length > 0 && (
        <ul className="section-grid">
          {sections.map((section) => (
            <li key={section.id} className="card section-card" data-ready={section.ready}>
              <h2>{section.label}</h2>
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
