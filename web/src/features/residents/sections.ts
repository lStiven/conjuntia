import type { MyStanding } from "../../api/generated/model";
import type { NavIconName } from "../../components/panel-nav/NavIcon";
import { texts } from "./texts";

export type SectionGroup = "conjunto" | "operacion" | "decisiones" | "unidad";

/** The routes of the finished screens; a section gains its path in the change that builds it. */
export type SectionRoute = "/c/$communityId/unidades";

/**
 * The sections of a community. Which ones a person sees is a convenience: every endpoint
 * checks permissions and capabilities itself, so hiding an entry is never a control. `kind`
 * is used only to choose menu entries, never to decide what a person may do.
 * `ready` is false until the screen exists; an unfinished one shows dimmed as "Próximo" (decided
 * 2026-12-11) and has no link.
 */
export interface Section {
  readonly id: string;
  readonly label: string;
  readonly icon: NavIconName;
  readonly hint: string;
  /** The menu group it sits in (the mockup's Conjunto, Operación and Decisiones). */
  readonly group: SectionGroup;
  /** The route of the screen; absent until it exists. */
  readonly to?: SectionRoute;
  readonly ready: boolean;
  readonly visibleTo: (standing: MyStanding) => boolean;
}

const holds = (permission: MyStanding["permissions"][number]) => (standing: MyStanding) =>
  standing.permissions.includes(permission);
const relatedToAUnit = (standing: MyStanding) => standing.relations.length > 0;
const owns = (standing: MyStanding) => standing.relations.some((r) => r.kind === "owner");
/** The owner or tenant of a unit sees its account status (account_status rules, 2026-12-08). */
const titular = (standing: MyStanding) =>
  standing.relations.some((r) => r.kind === "owner" || r.kind === "tenant");

const s = texts.sections;

export const SECTIONS: readonly Section[] = [
  {
    id: "units",
    icon: "building",
    ...s.units,
    group: "conjunto",
    to: "/c/$communityId/unidades",
    ready: true,
    visibleTo: holds("units.manage"),
  },
  {
    id: "roles",
    icon: "key",
    ...s.roles,
    group: "conjunto",
    ready: false,
    visibleTo: holds("community.configure"),
  },
  {
    id: "rules",
    icon: "sliders",
    ...s.rules,
    group: "conjunto",
    ready: false,
    visibleTo: holds("community.configure"),
  },
  {
    id: "account",
    icon: "doc",
    ...s.account,
    group: "conjunto",
    ready: false,
    visibleTo: (standing) => holds("units.manage")(standing) || titular(standing),
  },
  {
    id: "gate",
    icon: "shield",
    ...s.gate,
    group: "operacion",
    ready: false,
    visibleTo: holds("gatehouse.operate"),
  },
  {
    id: "reservations",
    icon: "calendar",
    ...s.reservations,
    group: "operacion",
    ready: false,
    visibleTo: holds("reservations.approve"),
  },
  {
    id: "requests",
    icon: "tool",
    ...s.requests,
    group: "operacion",
    ready: false,
    visibleTo: holds("service_requests.handle"),
  },
  {
    id: "assemblies",
    icon: "vote",
    ...s.assemblies,
    group: "decisiones",
    ready: false,
    visibleTo: (standing) => holds("events.convene")(standing) || owns(standing),
  },
  {
    id: "my-unit",
    icon: "home",
    ...s.myUnit,
    group: "unidad",
    ready: false,
    visibleTo: relatedToAUnit,
  },
];

/** The sections this person sees in the menu: the finished ones open, the rest show as coming. */
export function visibleSections(standing: MyStanding): Section[] {
  return SECTIONS.filter((section) => section.visibleTo(standing));
}

const GROUP_ORDER: readonly SectionGroup[] = ["conjunto", "operacion", "decisiones", "unidad"];

/** The visible sections laid out by menu group, in the mockup's order; empty groups are left out. */
export function sectionGroups(
  sections: readonly Section[],
): { group: SectionGroup; items: Section[] }[] {
  return GROUP_ORDER.map((group) => ({
    group,
    items: sections.filter((section) => section.group === group),
  })).filter((entry) => entry.items.length > 0);
}
