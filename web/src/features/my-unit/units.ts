import { useState } from "react";
import type { MyStanding, RelationKind } from "../../api/generated/model";

/** A unit the person is related to, by their strongest relation with it. */
export interface MyUnit {
  readonly id: string;
  readonly tower: string;
  readonly number: string;
  readonly kind: RelationKind;
}

const STRENGTH: readonly RelationKind[] = ["owner", "tenant", "household"];

/** The person's units, each one once, those they answer for (owner, then tenant) first. */
export function myUnits(standing: MyStanding): MyUnit[] {
  const units = new Map<string, MyUnit>();
  for (const kind of STRENGTH) {
    for (const relation of standing.relations) {
      if (relation.kind === kind && !units.has(relation.unit_id)) {
        const { unit_id: id, tower, number } = relation;
        units.set(id, { id, tower, number, kind });
      }
    }
  }
  return [...units.values()];
}

/** An owner or tenant: whoever sees the account status and authorises visitors. */
export function isTitular(unit: MyUnit): boolean {
  return unit.kind !== "household";
}

const keyOf = (communityId: string) => `mc-unit:${communityId}`;

function readChoice(communityId: string): string | null {
  try {
    return window.sessionStorage.getItem(keyOf(communityId));
  } catch {
    return null; // storage blocked: the first unit is as good a start as any
  }
}

/**
 * The unit the resident's screens show. The choice is kept for the tab, only its id, so going
 * from "Mi unidad" to "Visitantes" stays in the same unit; an id that is not one of the
 * person's units any more falls back to the first.
 */
export function useChosenUnit(
  communityId: string,
  units: readonly MyUnit[],
): readonly [MyUnit | undefined, (unitId: string) => void] {
  const [chosen, setChosen] = useState(() => readChoice(communityId));
  const choose = (unitId: string) => {
    setChosen(unitId);
    try {
      window.sessionStorage.setItem(keyOf(communityId), unitId);
    } catch {
      // Storage blocked: the choice lasts while this screen is open.
    }
  };
  return [units.find((unit) => unit.id === chosen) ?? units[0], choose];
}
