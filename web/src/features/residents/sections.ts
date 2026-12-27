import type { MyStanding } from "../../api/generated/model";
import type { NavIconName } from "../../components/panel-nav/NavIcon";
import type { CommunityPreviewSlug } from "../preview";
import { texts } from "./texts";

export type SectionGroup = "conjunto" | "operacion" | "decisiones" | "comunicacion" | "unidad";

/** The routes of the finished screens; a section gains its path in the change that builds it. */
export type SectionRoute =
  | "/c/$communityId/unidades"
  | "/c/$communityId/residentes"
  | "/c/$communityId/roles"
  | "/c/$communityId/reglas"
  | "/c/$communityId/estado-de-cuenta"
  | "/c/$communityId/porteria"
  | "/c/$communityId/porteria/paquetes"
  | "/c/$communityId/porteria/minuta"
  | "/c/$communityId/mi-unidad"
  | "/c/$communityId/visitantes"
  | "/c/$communityId/paquetes";

interface SectionBase {
  readonly id: string;
  readonly label: string;
  readonly icon: NavIconName;
  readonly hint: string;
  /** The menu group it sits in (the mockup's Conjunto, Operación, Decisiones...). */
  readonly group: SectionGroup;
  readonly visibleTo: (standing: MyStanding) => boolean;
}

/**
 * The sections of a community. Which ones a person sees is a convenience: every endpoint
 * checks permissions and capabilities itself, so hiding an entry is never a control.
 * A finished section has its route. One that is not connected yet opens a preview with example
 * data (decided 2026-12-11 at the author's request: a client must see the whole product); its
 * preview is deleted in the change that brings the real screen.
 */
export type Section =
  | (SectionBase & { readonly ready: true; readonly to: SectionRoute })
  | (SectionBase & {
      readonly ready: false;
      readonly preview: CommunityPreviewSlug;
      /**
       * The resident's own version, for whoever sees the section through a unit relation and
       * lacks the staff permission: they see only their unit, never the staff screen.
       */
      readonly residentPreview?: {
        readonly slug: CommunityPreviewSlug;
        readonly staffPermission: Permission;
      };
    });

type Permission = MyStanding["permissions"][number];

/** The preview this person opens for an unconnected section. */
export function previewOf(
  section: Section & { readonly ready: false },
  standing: MyStanding,
): CommunityPreviewSlug {
  const resident = section.residentPreview;
  return resident !== undefined && !standing.permissions.includes(resident.staffPermission)
    ? resident.slug
    : section.preview;
}

const holds = (permission: Permission) => (standing: MyStanding) =>
  standing.permissions.includes(permission);
const relatedToAUnit = (standing: MyStanding) => standing.relations.length > 0;
const owns = (standing: MyStanding) => standing.relations.some((r) => r.kind === "owner");
/** The owner or tenant of a unit authorises its visitors (gatehouse rules, 2026-12-07). */
const titular = (standing: MyStanding) =>
  standing.relations.some((r) => r.kind === "owner" || r.kind === "tenant");

const s = texts.sections;

export const SECTIONS: readonly Section[] = [
  {
    id: "units",
    icon: "building",
    ...s.units,
    group: "conjunto",
    ready: true,
    to: "/c/$communityId/unidades",
    visibleTo: holds("units.manage"),
  },
  {
    id: "people",
    icon: "users",
    ...s.people,
    group: "conjunto",
    ready: true,
    to: "/c/$communityId/residentes",
    visibleTo: holds("units.manage"),
  },
  {
    id: "roles",
    icon: "key",
    ...s.roles,
    group: "conjunto",
    ready: true,
    to: "/c/$communityId/roles",
    visibleTo: holds("community.configure"),
  },
  {
    id: "rules",
    icon: "sliders",
    ...s.rules,
    group: "conjunto",
    ready: true,
    to: "/c/$communityId/reglas",
    visibleTo: holds("community.configure"),
  },
  {
    id: "account",
    icon: "doc",
    ...s.account,
    group: "conjunto",
    ready: true,
    to: "/c/$communityId/estado-de-cuenta",
    visibleTo: holds("units.manage"),
  },
  {
    id: "gate",
    icon: "shield",
    ...s.gate,
    group: "operacion",
    ready: true,
    to: "/c/$communityId/porteria",
    visibleTo: holds("gatehouse.operate"),
  },
  {
    id: "gate-packages",
    icon: "box",
    ...s.gatePackages,
    group: "operacion",
    ready: true,
    to: "/c/$communityId/porteria/paquetes",
    visibleTo: holds("gatehouse.operate"),
  },
  {
    id: "gate-log",
    icon: "doc",
    ...s.gateLog,
    group: "operacion",
    ready: true,
    to: "/c/$communityId/porteria/minuta",
    visibleTo: holds("gatehouse.operate"),
  },
  {
    id: "reservations",
    icon: "calendar",
    ...s.reservations,
    group: "operacion",
    ready: false,
    preview: "reservas",
    visibleTo: holds("reservations.approve"),
  },
  {
    id: "requests",
    icon: "tool",
    ...s.requests,
    group: "operacion",
    ready: false,
    preview: "solicitudes",
    visibleTo: holds("service_requests.handle"),
  },
  {
    id: "assemblies",
    icon: "vote",
    ...s.assemblies,
    group: "decisiones",
    ready: false,
    preview: "asambleas",
    residentPreview: { slug: "mis-asambleas", staffPermission: "events.convene" },
    visibleTo: (standing) => holds("events.convene")(standing) || owns(standing),
  },
  {
    id: "lottery",
    icon: "parking",
    ...s.lottery,
    group: "decisiones",
    ready: false,
    preview: "sorteo",
    residentPreview: { slug: "mi-sorteo", staffPermission: "events.convene" },
    visibleTo: (standing) => holds("events.convene")(standing) || owns(standing),
  },
  {
    // Only the administrators publish (ROADMAP, M8 announcements, 2026-11-30); until their own
    // permission exists, the menu shows it to whoever configures the community.
    id: "notices",
    icon: "megaphone",
    ...s.notices,
    group: "comunicacion",
    ready: false,
    preview: "avisos",
    visibleTo: holds("community.configure"),
  },
  {
    id: "my-unit",
    icon: "building", // the start already has the house, side by side on a phone
    ...s.myUnit,
    group: "unidad",
    ready: true,
    to: "/c/$communityId/mi-unidad",
    visibleTo: relatedToAUnit,
  },
  {
    id: "visitors",
    icon: "key",
    ...s.visitors,
    group: "unidad",
    ready: true,
    to: "/c/$communityId/visitantes",
    visibleTo: titular,
  },
  {
    id: "packages",
    icon: "gift",
    ...s.packages,
    group: "unidad",
    ready: true,
    to: "/c/$communityId/paquetes",
    visibleTo: relatedToAUnit,
  },
  {
    id: "inbox",
    icon: "inbox",
    ...s.inbox,
    group: "unidad",
    ready: false,
    preview: "bandeja",
    visibleTo: relatedToAUnit,
  },
];

/** The sections this person sees in the menu: the finished ones and the previews. */
export function visibleSections(standing: MyStanding): Section[] {
  return SECTIONS.filter((section) => section.visibleTo(standing));
}

/** The preview this person may open at `slug`, or null (unknown, or not one of theirs). */
export function visiblePreview(standing: MyStanding, slug: string): CommunityPreviewSlug | null {
  for (const section of visibleSections(standing)) {
    if (!section.ready && previewOf(section, standing) === slug) {
      return previewOf(section, standing);
    }
  }
  return null;
}

/**
 * The screens each role uses most, in the order they earn a place in the phone's bottom bar
 * (design roadmap 2.1, approved by the author 2026-12-15): administration gets Unidades,
 * Residentes and Estado de cuenta; the gatehouse Portería, Paquetes and Minuta (stage 3, mockup
 * "MC · 11"); a resident Mi unidad, Visitantes
 * and Paquetes (stage 2, mockup "MC · 7"). Configuration (Roles, Reglas) and the rest go in "Más".
 */
const BAR_ORDER: readonly string[] = [
  "units",
  "people",
  "account",
  "gate",
  "gate-packages",
  "gate-log",
  "my-unit",
  "visitors",
  "packages",
];

/** The start and up to three sections for the phone's bottom bar, by the role's use. */
export function barEntries(standing: MyStanding): string[] {
  const visible = new Set(visibleSections(standing).map((section) => section.id));
  return ["home", ...BAR_ORDER.filter((id) => visible.has(id)).slice(0, 3)];
}

/**
 * The menu entry of the open screen, from the path after the community (`""` is the start): a
 * finished section by its route, a preview by its slug. Its sub-pages count as it (a unit's
 * detail is under Unidades) unless they have an entry of their own (Minuta, under Portería).
 */
export function activeEntry(standing: MyStanding, path: string): string | undefined {
  if (path === "") {
    return "home";
  }
  const holding = visibleSections(standing)
    .map((section) => ({
      id: section.id,
      route: section.ready
        ? section.to.replace("/c/$communityId/", "")
        : previewOf(section, standing),
    }))
    .filter(({ route }) => `${path}/`.startsWith(`${route}/`));
  return holding.toSorted((a, b) => b.route.length - a.route.length)[0]?.id;
}

const GROUP_ORDER: readonly SectionGroup[] = [
  "conjunto",
  "operacion",
  "decisiones",
  "comunicacion",
  "unidad",
];

/** The visible sections laid out by menu group, in the mockup's order; empty groups are left out. */
export function sectionGroups(
  sections: readonly Section[],
): { group: SectionGroup; items: Section[] }[] {
  return GROUP_ORDER.map((group) => ({
    group,
    items: sections.filter((section) => section.group === group),
  })).filter((entry) => entry.items.length > 0);
}

/**
 * The menu (design roadmap 1.4, mockup "MC · 9"): the finished sections by group and, apart, the
 * ones still coming, for the closed "Próximamente". Whoever has no finished section yet (only
 * reservations, for example) keeps them in their groups: closing them would leave an empty menu.
 */
export function menuSections(standing: MyStanding): {
  groups: { group: SectionGroup; items: Section[] }[];
  coming: Section[];
} {
  const visible = visibleSections(standing);
  const ready = visible.filter((section) => section.ready);
  return ready.length === 0
    ? { groups: sectionGroups(visible), coming: [] }
    : { groups: sectionGroups(ready), coming: visible.filter((section) => !section.ready) };
}
