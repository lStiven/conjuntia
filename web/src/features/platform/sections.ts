import type { NavIconName } from "../../components/panel-nav/NavIcon";
import type { PlatformPreviewSlug } from "../preview";
import { texts } from "./texts";

/**
 * The platform panel's sections. One that is not connected yet opens its preview with example
 * data (decided 2026-12-11); `ready` turns true, with its route, in the change that brings the
 * screen.
 */
interface SectionBase {
  readonly id: string;
  readonly label: string;
  readonly icon: NavIconName;
  readonly hint: string;
}

/** A connected section: its screen has a static route. */
export interface ReadyPlatformSection extends SectionBase {
  readonly ready: true;
  readonly to: "/plataforma/crear";
}

/** A section not connected yet: it opens its preview at `/plataforma/$section`. */
export interface PreviewPlatformSection extends SectionBase {
  readonly ready: false;
  readonly preview: PlatformPreviewSlug;
}

export type PlatformSection = ReadyPlatformSection | PreviewPlatformSection;

const s = texts.sections;

export const PLATFORM_SECTIONS: readonly PlatformSection[] = [
  // No endpoint lists every community yet (only `GET /me/communities`): it waits for the author.
  { id: "communities", icon: "building", ...s.communities, ready: false, preview: "conjuntos" },
  { id: "create", icon: "plus", ...s.create, ready: true, to: "/plataforma/crear" },
];

/** The preview at `slug`, or null when there is none. */
export function platformPreview(slug: string): PlatformPreviewSlug | null {
  for (const section of PLATFORM_SECTIONS) {
    if (!section.ready && section.preview === slug) {
      return section.preview;
    }
  }
  return null;
}
