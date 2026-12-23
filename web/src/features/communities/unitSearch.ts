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
