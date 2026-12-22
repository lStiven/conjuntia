import { useId } from "react";
import "./appearance.css";
import {
  PALETTES,
  THEMES,
  setPalette,
  setTheme,
  toggleDayNight,
  useAppearance,
} from "./appearance";
import { swatches, texts, type MiniColors } from "./texts";

/** One mode of a palette in miniature: the page, a card with a title, two lines, an accent bar
 * and a support dot. Decorative: the label's name is what assistive technology reads. */
function Mini({ colors }: { colors: MiniColors }) {
  return (
    <span
      className="mini-screen"
      style={{
        "--m-bg": colors.bg,
        "--m-surface": colors.surface,
        "--m-ink": colors.ink,
        "--m-accent": colors.accent,
        "--m-support": colors.support,
      }}
    >
      <span className="mini-card">
        <span className="mini-line title" />
        <span className="mini-line" />
        <span className="mini-row">
          <span className="mini-button" />
          <span className="mini-dot" />
        </span>
      </span>
    </span>
  );
}

/** The day/night switch and the appearance menu, shown next to the profile avatar. */
export function AppearanceControls() {
  const appearance = useAppearance();
  const menuId = useId();
  const themeName = useId();
  const paletteName = useId();

  return (
    <div className="appearance">
      <button type="button" className="icon-btn" aria-label={texts.toggle} onClick={toggleDayNight}>
        <svg className="moon" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z" />
        </svg>
        <svg className="sun" viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
        </svg>
      </button>
      <button
        type="button"
        className="icon-btn"
        aria-label={texts.open}
        title={texts.open}
        popoverTarget={menuId}
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 22a1 1 0 0 1 0-20 10 9 0 0 1 10 9 5 5 0 0 1-5 5h-2.25a1.75 1.75 0 0 0-1.4 2.8l.3.4a1.75 1.75 0 0 1-1.4 2.8z" />
          <circle cx="13.5" cy="6.5" r=".5" />
          <circle cx="17.5" cy="10.5" r=".5" />
          <circle cx="6.5" cy="12.5" r=".5" />
          <circle cx="8.5" cy="7.5" r=".5" />
        </svg>
      </button>
      <div id={menuId} className="appearance-menu" popover="auto">
        <fieldset className="appearance-group">
          <legend className="appearance-label">{texts.themeTitle}</legend>
          <div className="segmented">
            {THEMES.map((theme) => (
              <label key={theme} className="segment">
                <input
                  type="radio"
                  name={themeName}
                  value={theme}
                  checked={appearance.theme === theme}
                  onChange={() => {
                    setTheme(theme);
                  }}
                />
                {texts.themes[theme]}
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset className="appearance-group">
          <legend className="appearance-label">{texts.paletteTitle}</legend>
          <div className="palettes">
            {PALETTES.map((palette) => (
              <label key={palette} className="palette">
                <input
                  type="radio"
                  name={paletteName}
                  value={palette}
                  checked={appearance.palette === palette}
                  onChange={() => {
                    setPalette(palette);
                  }}
                />
                {/* The palette as a small screen, day beside night (design roadmap 2.8). */}
                <span className="mini" aria-hidden="true">
                  <Mini colors={swatches[palette].day} />
                  <Mini colors={swatches[palette].night} />
                </span>
                {texts.palettes[palette]}
              </label>
            ))}
          </div>
        </fieldset>
      </div>
    </div>
  );
}
