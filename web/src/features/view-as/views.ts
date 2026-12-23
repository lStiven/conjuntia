import type { MyStanding, RelationKind } from "../../api/generated/model";

/** Whose screens the developer looks at. "real" changes nothing. */
export type View =
  "real" | "administrator" | "owner" | "tenant" | "household" | "gatehouse" | "guest";

export const VIEWS: readonly View[] = [
  "real",
  "administrator",
  "owner",
  "tenant",
  "household",
  "gatehouse",
  "guest",
];

const RELATION: Partial<Record<View, RelationKind>> = {
  owner: "owner",
  tenant: "tenant",
  household: "household",
};

/** Why the account cannot lend itself to a view, or null when it can. */
export function missingFor(view: View, standing: MyStanding | null): "unit" | "role" | null {
  if (standing === null) {
    return null; // no community opened yet: nothing to judge
  }
  if (RELATION[view] !== undefined && standing.relations.length === 0) {
    return "unit";
  }
  if (view === "administrator" && !standing.permissions.includes("units.manage")) {
    return "role";
  }
  return null;
}

/**
 * The person's standing reduced to one role. It never adds a permission or a unit the account
 * lacks, except the gatehouse's, whose sections are only previews; the backend decides anyway.
 */
export function standingAs(view: View, standing: MyStanding): MyStanding {
  if (view === "real") {
    return standing;
  }
  const kind = RELATION[view];
  const seen: MyStanding = {
    ...standing,
    is_platform_administrator: false,
    permissions: [],
    relations: [],
  };
  if (kind !== undefined) {
    const units = new Map(standing.relations.map((relation) => [relation.unit_id, relation]));
    // A resident is never read-only: that is the platform's own notice.
    return {
      ...seen,
      read_only: false,
      relations: Array.from(units.values(), (relation) => ({ ...relation, kind })),
    };
  }
  if (view === "administrator") {
    return { ...seen, permissions: standing.permissions };
  }
  return view === "gatehouse"
    ? { ...seen, read_only: false, permissions: ["gatehouse.operate"] }
    : { ...seen, read_only: false };
}
