import type { UnitResponse } from "../../api/generated/model";

const clean = (value: string) => value.trim().toLocaleLowerCase("es-CO");

/**
 * The unit the administrator typed. There is no endpoint that searches units, so the list the
 * screen already has is searched; tower and number are compared without case or edge spaces.
 */
export function findUnit(
  units: readonly UnitResponse[],
  tower: string,
  number: string,
): UnitResponse | undefined {
  // What was typed exactly wins: "A-1" and "a-1" can be two units, so folding case comes second.
  return (
    units.find((unit) => unit.tower === tower.trim() && unit.number === number.trim()) ??
    units.find((unit) => clean(unit.tower) === clean(tower) && clean(unit.number) === clean(number))
  );
}

/** Which units the list shows; `null` is every tower, `""` the units that have none. */
export interface UnitFilter {
  readonly tower: string | null;
  readonly number: string;
}

const inOrder = new Intl.Collator("es-CO", { numeric: true });

/** Each tower of the units once, "2" before "10". */
export function towersOf(units: readonly UnitResponse[]): readonly string[] {
  return [...new Set(units.map((unit) => unit.tower))].toSorted(inOrder.compare);
}

/** The units of the tower whose number contains what was typed. */
export function filterUnits(
  units: readonly UnitResponse[],
  { tower, number }: UnitFilter,
): readonly UnitResponse[] {
  const typed = clean(number);
  return units.filter(
    (unit) => (tower === null || unit.tower === tower) && clean(unit.number).includes(typed),
  );
}
