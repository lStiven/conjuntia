import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { AppearanceControls } from "../appearance/AppearanceControls";
import "./site-header.css";

export interface SiteHeaderProps {
  /** In-page links (`href` is a fragment such as `#dia`), shown on wide screens. */
  sections?: readonly { readonly id: string; readonly label: string }[];
  /** The "Ingresar" button; the sign-in page itself does not show it. */
  showSignIn?: boolean;
  /** Where the person is, next to the brand (the signed-in area names the community). */
  context?: ReactNode;
  /** Controls of the signed-in area, before the appearance controls. */
  children?: ReactNode;
}

const NO_SECTIONS: NonNullable<SiteHeaderProps["sections"]> = [];

/** The brand, the appearance controls and, on the public page, its sections. */
export function SiteHeader({
  sections = NO_SECTIONS,
  showSignIn = false,
  context,
  children,
}: SiteHeaderProps) {
  return (
    <header className="site-header">
      <div className="site-header-inner">
        <Link to="/" className="brand">
          <span className="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 24 24">
              <path d="M4 21V9l6-4v16M10 21V3l10 5v13M2 21h20M14 11h2M14 15h2" />
            </svg>
          </span>
          Mi Conjunto
        </Link>
        {context}
        {sections.length > 0 && (
          <nav className="site-nav" aria-label="Secciones">
            {sections.map((section) => (
              <a key={section.id} href={`#${section.id}`}>
                {section.label}
              </a>
            ))}
          </nav>
        )}
        <div className="site-tools">
          {children}
          <AppearanceControls />
          {showSignIn && (
            <Link to="/ingresar" className="btn main">
              Ingresar
            </Link>
          )}
        </div>
      </div>
    </header>
  );
}
