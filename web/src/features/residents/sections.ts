import type { MyStanding } from "../../api/generated/model";
import { texts } from "./texts";

/**
 * The sections of a community. Which ones a person sees is a convenience: every endpoint
 * checks permissions and capabilities itself, so hiding an entry is never a control. `kind`
 * is used only to choose menu entries, never to decide what a person may do.
 * `ready` is false until the screen exists; unfinished ones show only in development.
 */
export interface Section {
  readonly id: string;
  readonly label: string;
  readonly hint: string;
  /** The route of the screen; absent until it exists. */
  readonly to?: "/c/$communityId/unidades";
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
    ...s.units,
    to: "/c/$communityId/unidades",
    ready: true,
    visibleTo: holds("units.manage"),
  },
  { id: "rules", ...s.rules, ready: false, visibleTo: holds("community.configure") },
  {
    id: "account",
    ...s.account,
    ready: false,
    visibleTo: (standing) => holds("units.manage")(standing) || titular(standing),
  },
  { id: "gate", ...s.gate, ready: false, visibleTo: holds("gatehouse.operate") },
  {
    id: "assemblies",
    ...s.assemblies,
    ready: false,
    visibleTo: (standing) => holds("events.convene")(standing) || owns(standing),
  },
  { id: "my-unit", ...s.myUnit, ready: false, visibleTo: relatedToAUnit },
];

/** The sections this person may open; unfinished ones only when `showUnfinished` (development). */
export function visibleSections(standing: MyStanding, showUnfinished: boolean): Section[] {
  return SECTIONS.filter(
    (section) => section.visibleTo(standing) && (section.ready || showUnfinished),
  );
}
