import { StateShape } from "../../components/shapes";
import { PLATFORM_SECTIONS } from "./sections";
import { texts } from "./texts";

/** The start of the platform panel: what can be done here, the unfinished ones marked as coming. */
export function PlatformHomePage() {
  return (
    <section className="community-home">
      <h1>{texts.home.title}</h1>
      <p className="muted-lead">{texts.home.intro}</p>
      <ul className="section-grid">
        {PLATFORM_SECTIONS.map((section) => (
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
    </section>
  );
}
