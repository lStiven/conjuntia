import { useSyncExternalStore } from "react";
import { chooseView, currentView, onStanding, realStanding } from "./state";
import { texts } from "./texts";
import { VIEWS, missingFor } from "./views";
import "./view-as.css";

/**
 * Development only: looks at the app as each role with one account. Choosing a view opens its
 * start from scratch (`open` reloads the page), so nothing read as another role stays around.
 */
export function ViewAs({ open }: { open: (path: string) => void }) {
  const standing = useSyncExternalStore(onStanding, realStanding);
  const current = currentView();
  return (
    <details className="view-as">
      <summary>{texts.open(texts.views[current].label)}</summary>
      <div className="view-as-panel">
        <strong>{texts.title}</strong>
        <ul>
          {VIEWS.map((view) => {
            const missing = missingFor(view, standing);
            return (
              <li key={view}>
                <button
                  type="button"
                  aria-pressed={view === current}
                  disabled={missing !== null}
                  onClick={() => {
                    open(chooseView(view));
                  }}
                >
                  <b>{texts.views[view].label}</b>
                  <span>{missing === null ? texts.views[view].hint : texts.missing[missing]}</span>
                </button>
              </li>
            );
          })}
        </ul>
        <p>{texts.note}</p>
      </div>
    </details>
  );
}
