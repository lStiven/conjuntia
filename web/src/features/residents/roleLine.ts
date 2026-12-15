import type { MyStanding } from "../../api/generated/model";
import { texts } from "./texts";

/**
 * Who the person is in this community, in the words of the start screen: the same sentence
 * the header shows under the name. A person who holds permissions is staff first; otherwise the
 * strongest relation to a unit says it (owner, then tenant, then household).
 */
export function roleLine(standing: MyStanding): string {
  const r = texts.role;
  if (standing.person_id === null && standing.is_platform_administrator) {
    return r.platform;
  }
  if (standing.permissions.includes("community.configure")) {
    return r.administration;
  }
  if (standing.permissions.length > 0) {
    return r.staff;
  }
  const order = ["owner", "tenant", "household"] as const;
  for (const kind of order) {
    const relation = standing.relations.find((entry) => entry.kind === kind);
    if (relation !== undefined) {
      return `${r[kind]} · ${r.unit(relation.tower, relation.number)}`;
    }
  }
  return r.staff;
}
