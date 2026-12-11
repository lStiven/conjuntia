import type { ReactNode } from "react";
import { StateShape } from "../shapes";
import "./panel-nav.css";

export interface PanelItem {
  readonly id: string;
  readonly label: string;
  /** False until its screen exists: the entry shows dimmed, as "Próximo", and is no link. */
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
   * How a finished entry becomes a link. The shell owns the routes, so each one passes its own
   * typed `Link`; this component only lays the menu out. Give the link `className="panel-link"`
   * and `activeProps={{ className: "panel-link on" }}`.
   */
  readonly renderLink: (item: PanelItem, label: ReactNode) => ReactNode;
}

/** The side menu of a panel (community or platform): groups of entries, finished or coming. */
export function PanelNav({ label, groups, soon, renderLink }: PanelNavProps) {
  return (
    <nav aria-label={label} className="panel-nav">
      {groups.map((group) => (
        <section key={group.title ?? "start"} className="panel-group">
          {group.title !== undefined && <h2 className="panel-group-title">{group.title}</h2>}
          <ul>
            {group.items.map((item) => (
              <li key={item.id}>
                {item.ready ? (
                  renderLink(item, item.label)
                ) : (
                  <span className="panel-link soon" aria-disabled="true">
                    <StateShape shape="pending" />
                    {item.label}
                    <span className="sr-only"> ({soon})</span>
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </nav>
  );
}
