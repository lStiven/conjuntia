import { useId, type ReactNode } from "react";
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
}

/** The side menu of a panel (community or platform): groups of entries, finished or coming. */
export function PanelNav({ label, groups, soon, renderLink }: PanelNavProps) {
  // A group with nothing to show (production hides the unfinished entries) leaves no title behind.
  const shown = groups.filter((group) => group.items.length > 0);
  return (
    <nav aria-label={label} className="panel-nav">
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
