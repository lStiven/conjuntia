import type { NavIconName } from "../../components/panel-nav/NavIcon";
import { texts } from "./texts";

/** A section of the platform panel: its screen has a static route. */
export interface PlatformSection {
  readonly id: string;
  readonly label: string;
  readonly icon: NavIconName;
  readonly hint: string;
  readonly ready: true;
  readonly to: "/plataforma/conjuntos" | "/plataforma/crear";
}

const s = texts.sections;

export const PLATFORM_SECTIONS: readonly PlatformSection[] = [
  {
    id: "communities",
    icon: "building",
    ...s.communities,
    ready: true,
    to: "/plataforma/conjuntos",
  },
  { id: "create", icon: "plus", ...s.create, ready: true, to: "/plataforma/crear" },
];
