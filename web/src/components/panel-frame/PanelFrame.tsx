import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { AppearanceControls } from "../appearance/AppearanceControls";
import { PanelNav, type PanelNavProps } from "../panel-nav/PanelNav";
import { SkeletonNav } from "../skeleton/Skeleton";
import { MAIN_ID, SkipLink } from "../skip-link/SkipLink";
import "../site-header/site-header.css";
import "./panel-frame.css";

export interface PanelFrameProps {
  /** The menu; absent while it is not known what the person may see. */
  readonly nav: PanelNavProps | null;
  /** True while the menu is still loading: placeholders stand in its place. */
  readonly navPending?: boolean;
  /** The sentence under the menu that explains the dimmed entries. */
  readonly legend: string;
  readonly skipLabel: string;
  /** Where the person is, in the top bar (the community or the platform). */
  readonly context: ReactNode;
  /** The person's own controls, after the appearance ones (sign out). */
  readonly actions: ReactNode;
  readonly children: ReactNode;
}

/**
 * The frame of the signed-in panels, from the approved mockup: a menu card with the brand on
 * the side, a top bar with where you are and your controls, and the screen. Nothing here knows
 * a business rule; the shells decide the menu and the screens.
 */
export function PanelFrame({
  nav,
  navPending = false,
  legend,
  skipLabel,
  context,
  actions,
  children,
}: PanelFrameProps) {
  return (
    <div className="panel-frame">
      <SkipLink label={skipLabel} />
      <aside className="panel-side">
        <Link to="/" className="brand">
          <span className="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 24 24">
              <path d="M4 21V9l6-4v16M10 21V3l10 5v13M2 21h20M14 11h2M14 15h2" />
            </svg>
          </span>
          Mi Conjunto
        </Link>
        {nav !== null && (
          <>
            <PanelNav {...nav} />
            <p className="panel-legend">{legend}</p>
          </>
        )}
        {nav === null && navPending && <SkeletonNav />}
      </aside>
      <div className="panel-body">
        <header className="panel-top">
          <div className="panel-context">{context}</div>
          <div className="panel-tools">
            <AppearanceControls />
            {actions}
          </div>
        </header>
        <main id={MAIN_ID} tabIndex={-1} className="panel-main">
          {children}
        </main>
      </div>
    </div>
  );
}
