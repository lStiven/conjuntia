import type { NavIconName } from "../../components/panel-nav/NavIcon";
import { texts } from "./texts";

/** The platform panel's sections. `ready` turns true in the change that brings the screen. */
export interface PlatformSection {
  readonly id: string;
  readonly label: string;
  readonly icon: NavIconName;
  readonly hint: string;
  readonly ready: boolean;
}

const s = texts.sections;

export const PLATFORM_SECTIONS: readonly PlatformSection[] = [
  // No endpoint lists every community yet (only `GET /me/communities`): it waits for the author.
  { id: "communities", icon: "building", ...s.communities, ready: false },
  { id: "create", icon: "plus", ...s.create, ready: false },
];
