import { useState, type CSSProperties, type ReactNode } from "react";
import { AppearanceControls } from "../appearance/AppearanceControls";
import { NavIcon } from "../panel-nav/NavIcon";
import {
  PanelNav,
  type PanelGroup,
  type PanelItem,
  type PanelNavProps,
} from "../panel-nav/PanelNav";
import { SidePanel } from "../side-panel/SidePanel";
import "./bottom-bar.css";

export interface BottomBarTexts {
  /** The entry that opens the rest of the menu ("Más"). */
  readonly more: string;
  /** Read after "Más" when the open screen is inside it. */
  readonly moreHere: string;
  /** The name of the sheet's menu, apart from the bar's own. */
  readonly moreSections: string;
  readonly close: string;
}

export interface BottomBarProps {
  readonly nav: PanelNavProps;
  readonly legend: string | null;
  readonly actions: ReactNode;
  readonly texts: BottomBarTexts;
}

/**
 * The menu of a panel on a phone (design roadmap 2.1, approved by the author 2026-12-13 and
 * 2026-12-15): a bar at the bottom, near the thumb, with the start and the three screens the
 * person's role uses most (`nav.primary`), and "Más", a bottom sheet with the rest of the menu
 * by group, the legend, the appearance controls and signing out. A dot on "Más" says the open
 * screen is in there. The header above stays one line.
 */
export function BottomBar({ nav, legend, actions, texts }: BottomBarProps) {
  // The sheet remembers the screen it was opened on: choosing an entry moves to another screen,
  // and the sheet closes behind the person with no effect to synchronise. Any change of screen
  // forgets it, so going back to that screen (the browser's Back) does not reopen it.
  const here = nav.activeId ?? "";
  const [openedOn, setOpenedOn] = useState<string | null>(null);
  const [seen, setSeen] = useState(here);
  if (seen !== here) {
    setSeen(here);
    setOpenedOn(null);
  }
  const open = openedOn === here;
  const setOpen = (value: boolean) => setOpenedOn(value ? here : null);
  const primary = nav.primary ?? [];
  const items = nav.groups.flatMap((group) => group.items);
  const bar = primary
    .map((id) => items.find((item) => item.id === id))
    .filter((item): item is PanelItem => item !== undefined);
  const rest: PanelGroup[] = nav.groups
    .map((group) => ({ ...group, items: group.items.filter((item) => !primary.includes(item.id)) }))
    .filter((group) => group.items.length > 0);
  const moreActive = nav.activeId !== undefined && !primary.includes(nav.activeId);

  // Where the pill sits: under the open screen's entry, or under "Más" when it is in there.
  const at = moreActive ? bar.length : bar.findIndex((item) => item.id === nav.activeId);
  const pill = { "--at": at, "--count": bar.length + 1 } as CSSProperties;

  return (
    <>
      <nav aria-label={nav.label} className="bottom-bar">
        <ul style={pill} className={at < 0 ? undefined : "marked"}>
          {bar.map((item) => (
            <li key={item.id}>
              {nav.renderLink(
                item,
                <>
                  <NavIcon name={item.icon} />
                  <span className="bottom-label">{item.label}</span>
                  {!item.ready && (
                    <>
                      <span className="sr-only"> ({nav.soon})</span>
                      <span className="soon-mark" aria-hidden="true" />
                    </>
                  )}
                </>,
                item.ready ? "bottom-link" : "bottom-link soon",
              )}
            </li>
          ))}
          <li>
            <button
              type="button"
              className={moreActive ? "bottom-link more on" : "bottom-link more"}
              aria-haspopup="dialog"
              aria-expanded={open}
              onClick={() => setOpen(true)}
            >
              <svg className="nav-icon" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M5 12h.01M12 12h.01M19 12h.01" />
              </svg>
              <span className="bottom-label">{texts.more}</span>
              {moreActive && (
                <>
                  <span className="more-dot" aria-hidden="true" />
                  <span className="sr-only"> ({texts.moreHere})</span>
                </>
              )}
            </button>
          </li>
        </ul>
      </nav>
      {open && (
        <SidePanel
          title={texts.more}
          closeLabel={texts.close}
          onClose={() => setOpen(false)}
          sheet
          footer={actions}
        >
          <div className="more-sheet">
            {rest.length > 0 && <PanelNav {...nav} label={texts.moreSections} groups={rest} />}
            {legend !== null && <p className="panel-legend">{legend}</p>}
            <AppearanceControls />
          </div>
        </SidePanel>
      )}
    </>
  );
}
