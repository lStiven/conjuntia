import { texts } from "./texts";

/** The platform panel's sections. `ready` turns true in the change that brings the screen. */
export interface PlatformSection {
  readonly id: string;
  readonly label: string;
  readonly hint: string;
  readonly ready: boolean;
}

const s = texts.sections;

export const PLATFORM_SECTIONS: readonly PlatformSection[] = [
  // No endpoint lists every community yet (only `GET /me/communities`): it waits for the author.
  { id: "communities", ...s.communities, ready: false },
  { id: "create", ...s.create, ready: false },
];

/** The sections to show: unfinished ones only in development (design system rule). */
export function visiblePlatformSections(showUnfinished: boolean): PlatformSection[] {
  return PLATFORM_SECTIONS.filter((section) => section.ready || showUnfinished);
}
