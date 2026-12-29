import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { AppearanceControls, PauseButton } from "../appearance/AppearanceControls";
import { BrandMark } from "../brand/Brand";
import { Landscape } from "../landscape/Landscape";
import { PanelNav, type PanelNavProps } from "../panel-nav/PanelNav";
import { SkeletonNav } from "../skeleton/Skeleton";
import { MAIN_ID, SkipLink } from "../skip-link/SkipLink";
import "../site-header/site-header.css";
import { BottomBar, type BottomBarTexts } from "./BottomBar";
import "./panel-frame.css";
import { NARROW, useMediaQuery } from "./useMediaQuery";

export interface PanelFrameProps {
  /** The menu; absent while it is not known what the person may see. */
  readonly nav: PanelNavProps | null;
  /** True while the menu is still loading: placeholders stand in its place. */
  readonly navPending?: boolean;
  /** The sentence under the menu that explains the dimmed entries, unless their group does. */
  readonly legend: string | null;
  readonly skipLabel: string;
  /** Where the person is, in the top bar (the community or the platform). */
  readonly context: ReactNode;
  /** The person's own controls, after the appearance ones (sign out). */
  readonly actions: ReactNode;
  /** The words of the phone menu's "Más" (design roadmap 2.1). */
  readonly moreTexts: BottomBarTexts;
  /** The start of a role: the landscape is behind it. Every other screen has a still ground. */
  readonly scene?: boolean;
  readonly children: ReactNode;
}

/** The bar's place while the menu loads, so the screen does not move when it arrives. */
function SkeletonBottomBar() {
  return <div className="bottom-bar skeleton-bottom" aria-hidden="true" />;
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
  moreTexts,
  scene = false,
  children,
}: PanelFrameProps) {
  const narrow = useMediaQuery(NARROW);
  // One tree for both widths, the screen always in the same place, so crossing 1040 px (a phone
  // turned, a window resized) never remounts it and the screen keeps what the person typed. On a
  // phone the menu is the bottom bar and the header one line; the appearance controls and signing
  // out live in "Más" (design roadmap 2.1); while there is no menu to hold them (the community or
  // the platform could not be loaded) signing out stays in the header.
  const inMore = narrow && (nav !== null || navPending);
  return (
    <div className={`panel-frame${narrow ? " narrow" : ""}${scene ? " on-scene" : ""}`}>
      {scene && <Landscape />}
      <SkipLink label={skipLabel} />
      {!narrow && (
        <aside className="panel-side">
          <Link to="/" className="brand">
            <BrandMark />
            Mi Conjunto
          </Link>
          {nav !== null && (
            <>
              <PanelNav {...nav} />
              {legend !== null && <p className="panel-legend">{legend}</p>}
            </>
          )}
          {nav === null && navPending && <SkeletonNav />}
        </aside>
      )}
      <div className="panel-body">
        <header className="panel-top">
          <div className="panel-context">{context}</div>
          <div className="panel-tools">
            {scene && <PauseButton />}
            {!narrow && <AppearanceControls />}
            {!inMore && actions}
          </div>
        </header>
        <main id={MAIN_ID} tabIndex={-1} className="panel-main">
          {children}
        </main>
      </div>
      {narrow && nav !== null && (
        <BottomBar nav={nav} legend={legend} actions={actions} texts={moreTexts} />
      )}
      {narrow && nav === null && navPending && <SkeletonBottomBar />}
    </div>
  );
}
