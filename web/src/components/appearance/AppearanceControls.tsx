import { useId } from "react";
import "./appearance.css";
import { THEMES, setPaused, setTheme, useAppearance, type Theme } from "./appearance";
import { texts } from "./texts";

const ICONS: Record<Theme, string> = {
  light:
    "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4",
  dark: "M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z",
};

/** Light or dark, the only choice of color a person has; the hour gives the rest. */
export function AppearanceControls() {
  const { theme } = useAppearance();
  const name = useId();
  return (
    <fieldset className="segmented">
      <legend className="sr-only">{texts.title}</legend>
      {THEMES.map((option) => (
        <label key={option} className="segment">
          <input
            type="radio"
            name={name}
            value={option}
            checked={theme === option}
            onChange={() => {
              setTheme(option);
            }}
          />
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d={ICONS[option]} />
          </svg>
          <span>{texts.themes[option]}</span>
        </label>
      ))}
    </fieldset>
  );
}

/** Stops and resumes the landscape: it moves by itself for longer than 5 s (WCAG 2.2.2). */
export function PauseButton() {
  const { paused } = useAppearance();
  return (
    <button
      type="button"
      className="icon-btn"
      aria-label={paused ? texts.resume : texts.pause}
      title={paused ? texts.resume : texts.pause}
      onClick={() => {
        setPaused(!paused);
      }}
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d={paused ? "M8 5l11 7-11 7z" : "M9 5v14M15 5v14"} />
      </svg>
    </button>
  );
}
