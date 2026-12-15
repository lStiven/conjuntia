import { useEffect, useId, useRef, type RefObject, type ReactNode } from "react";
import { NavIcon, type NavIconName } from "./NavIcon";
import "./panel-nav.css";

export interface PanelItem {
  readonly id: string;
  readonly label: string;
  readonly icon: NavIconName;
  /**
   * False until its screen is connected: the entry shows dimmed, with a hollow square and
   * "Próximo" for screen readers, and links to the section's preview (decided 2026-12-11).
   */
  readonly ready: boolean;
}

export interface PanelGroup {
  /** Absent for the first, untitled group (the start). */
  readonly title?: string;
  readonly items: readonly PanelItem[];
}

export interface PanelNavProps {
  /** The accessible name of the navigation. */
  readonly label: string;
  readonly groups: readonly PanelGroup[];
  /** The word read after a dimmed entry ("Próximo"). */
  readonly soon: string;
  /**
   * How an entry becomes a link. The shell owns the routes, so each one passes its own typed
   * `Link`; this component only lays the menu out. Give the link `className={className}` and
   * `activeProps={{ className: `${className} on` }}`.
   */
  readonly renderLink: (item: PanelItem, label: ReactNode, className: string) => ReactNode;
  /**
   * The entries of the phone's bottom bar, in order (design roadmap 2.1): the start and the
   * three screens the person's role uses most. Everything else goes in "Más".
   */
  readonly primary?: readonly string[];
  /** The entry of the open screen, so "Más" can say the screen is inside it. */
  readonly activeId?: string;
}

/** The side menu of a panel (community or platform): groups of entries, finished or coming. */
export function PanelNav({ label, groups, soon, renderLink }: PanelNavProps) {
  // A group with nothing to show (production hides the unfinished entries) leaves no title behind.
  const shown = groups.filter((group) => group.items.length > 0);
  const nav = useRef<HTMLElement>(null);
  useActiveIndicator(nav);
  return (
    <nav aria-label={label} className="panel-nav" ref={nav}>
      {shown.map((group) => (
        <PanelGroupList
          key={group.title ?? "start"}
          group={group}
          soon={soon}
          renderLink={renderLink}
        />
      ))}
    </nav>
  );
}

/**
 * The tab indicator (web/CLAUDE.md, interaction patterns): the tint and bar of the open entry is
 * one element that slides to the entry that becomes open, so the person sees where they went.
 * The router marks the open link with the class `on`; this reads that class, and so it needs
 * no knowledge of the routes. Placement is written as custom properties that the stylesheet
 * turns into a `transform`. The first placement is never animated, and reduced motion removes
 * the movement in the stylesheet while the indicator still marks the open entry.
 */
function useActiveIndicator(nav: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const element = nav.current;
    if (element === null) {
      return undefined;
    }
    const place = () => {
      const active = element.querySelector<HTMLElement>(".panel-link.on");
      if (active === null) {
        element.removeAttribute("data-indicator");
        return;
      }
      element.style.setProperty("--ind-x", `${String(active.offsetLeft)}px`);
      element.style.setProperty("--ind-y", `${String(active.offsetTop)}px`);
      element.style.setProperty("--ind-w", `${String(active.offsetWidth)}px`);
      element.style.setProperty("--ind-h", `${String(active.offsetHeight)}px`);
      element.setAttribute("data-indicator", active.classList.contains("soon") ? "soon" : "on");
    };
    place();
    // After the first placement has been painted, later ones may move.
    const frame = requestAnimationFrame(() => element.setAttribute("data-ready", ""));
    const changes = new MutationObserver(place);
    changes.observe(element, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: ["class"],
    });
    const resizes = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(place);
    resizes?.observe(element);
    // A font that arrives late changes the width of the links without resizing the menu.
    const fonts = typeof document.fonts === "undefined" ? null : document.fonts;
    fonts?.addEventListener("loadingdone", place);
    return () => {
      cancelAnimationFrame(frame);
      changes.disconnect();
      resizes?.disconnect();
      fonts?.removeEventListener("loadingdone", place);
    };
  }, [nav]);
}

function PanelGroupList({
  group,
  soon,
  renderLink,
}: Pick<PanelNavProps, "soon" | "renderLink"> & { group: PanelGroup }) {
  const titleId = useId();
  return (
    <div className="panel-group">
      {/* Not a heading: the menu's titles would come before the page's h1 in the outline. */}
      {group.title !== undefined && (
        <p id={titleId} className="panel-group-title">
          {group.title}
        </p>
      )}
      <ul aria-labelledby={group.title === undefined ? undefined : titleId}>
        {group.items.map((item) => (
          <li key={item.id}>
            {item.ready
              ? renderLink(item, <ItemLabel item={item} />, "panel-link")
              : renderLink(
                  item,
                  <>
                    <ItemLabel item={item} />
                    <span className="sr-only"> ({soon})</span>
                    {/* The hollow square: "not built yet" is none of the four state shapes. */}
                    <span className="soon-mark" aria-hidden="true" />
                  </>,
                  "panel-link soon",
                )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function ItemLabel({ item }: { item: PanelItem }) {
  return (
    <>
      <NavIcon name={item.icon} />
      {item.label}
    </>
  );
}
