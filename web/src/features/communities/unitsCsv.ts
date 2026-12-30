/**
 * What a units file would do, told before it is sent: the units it creates, or the coefficients
 * it changes. The rules are the backend's (`unit_csv.py`, `unit.py`), repeated only to say in
 * Spanish what it would refuse; its answer is the truth.
 */
import type { UnitResponse } from "../../api/generated/model";
import { checkRows, decimalDot, type CsvColumn, type CsvRow } from "../../components/csv-card/csv";
import type { CsvReview } from "../../components/csv-card/task";
import {
  distanceToHundred,
  fromMillionths,
  sumCoefficients,
  toMillionths,
  withComma,
} from "./coefficient";
import { texts } from "./texts";
import { inOrder, unitName } from "./unitSearch";

const t = texts.files;
const NAME_MAX = 50;
const HUNDRED = 100_000_000n;

/** The columns that say which unit a row is about, in every file. */
export const PLACE_COLUMNS: readonly CsvColumn[] = [
  { key: "tower", ...t.columns.tower },
  { key: "number", ...t.columns.number },
];
export const UNIT_COLUMNS: readonly CsvColumn[] = [
  ...PLACE_COLUMNS,
  { key: "coefficient", ...t.columns.coefficient, fromSheet: decimalDot },
];

type Units = readonly UnitResponse[];

/** What a cell with a name says: the backend trims it and joins its inner spaces. */
export const cellText = (cell = "") => cell.trim().replaceAll(/\s+/g, " ");

const keyOf = (tower: string, number: string) => JSON.stringify([tower, number]);

/** Finds a unit by the tower and number of a row, or says why there is none. */
export function unitLookup(units: Units): (tower: string, number: string) => UnitResponse | string {
  const known = new Map(units.map((unit) => [keyOf(unit.tower, unit.number), unit]));
  const towers = new Set(units.map(({ tower }) => tower));
  return (tower, number) => {
    if (number === "") {
      return t.errors.noNumber;
    }
    const unit = known.get(keyOf(tower, number));
    if (unit !== undefined) {
      return unit;
    }
    if (tower === "") {
      return t.errors.noTowerlessUnit(number);
    }
    return towers.has(tower) ? t.errors.noUnit(tower, number) : t.errors.noTower(tower);
  };
}

/** A coefficient with its six decimals, or what is wrong with it. */
function readCoefficient(cell: string): { readonly value: string } | string {
  if (cell === "") {
    return t.errors.noCoefficient;
  }
  if (/^\d+,\d+$/.test(cell)) {
    return t.errors.comma(cell, cell.replace(",", "."));
  }
  if (!/^\d+(\.\d+)?$/.test(cell)) {
    return t.errors.notNumber(cell);
  }
  const millionths = toMillionths(cell);
  if (millionths === null) {
    return t.errors.decimals(cell);
  }
  return millionths > 0n && millionths <= HUNDRED
    ? { value: fromMillionths(millionths) }
    : t.errors.range;
}

/**
 * The rows of a units file. `find` says which unit a row is about, or what is wrong with it: a
 * file that creates units and one that changes them do not ask the same.
 */
function readUnits<Found extends object>(
  rows: readonly CsvRow[],
  find: (tower: string, number: string) => Found | string,
) {
  const seen = new Map<string, number>();
  return checkRows(rows, (cells, line) => {
    const tower = cellText(cells[0]);
    const number = cellText(cells[1]);
    const found = find(tower, number);
    if (typeof found === "string") {
      return found;
    }
    const first = seen.get(keyOf(tower, number));
    if (first !== undefined) {
      return t.errors.repeated(first);
    }
    seen.set(keyOf(tower, number), line);
    const coefficient = readCoefficient(cellText(cells[2]));
    return typeof coefficient === "string"
      ? coefficient
      : { ...found, name: unitName(tower, number), coefficient: coefficient.value };
  });
}

/** What the total does, and whether it ends on the wrong side of 100 %. */
function totals(before: readonly string[], after: readonly string[], tolerance: string | null) {
  const from = sumCoefficients(before);
  const to = sumCoefficients(after);
  if (from === null || to === null) {
    return { note: null, side: null };
  }
  const distance = distanceToHundred(to, tolerance);
  const even = distance === null || distance.gap === "0.000000" || distance.withinTolerance;
  return {
    note:
      before.length === 0
        ? t.create.firstTotal(withComma(to))
        : t.total(withComma(from), withComma(to)),
    side: even === true ? null : distance.below ? "below" : "above",
  } as const;
}

const sentences = (...parts: readonly (string | null)[]) =>
  parts.filter((part) => part !== null).join(" ") || null;

export function reviewCreate(units: Units, tolerance: string | null) {
  const find = unitLookup(units);
  return (rows: readonly CsvRow[]): CsvReview => {
    const { items, problems } = readUnits(rows, (tower, number) => {
      if (number === "") {
        return t.errors.noNumber;
      }
      if (tower.length > NAME_MAX) {
        return t.errors.longTower;
      }
      return number.length > NAME_MAX
        ? t.errors.longNumber
        : { exists: typeof find(tower, number) !== "string" };
    });
    const fresh = items.filter(({ exists }) => !exists);
    const already = items.length - fresh.length;
    if (fresh.length === 0) {
      return {
        problems,
        title: t.create.allExist,
        rows: [],
        note: t.create.allExistNote,
        warning: null,
        action: null,
      };
    }
    const now = units.map(({ coefficient }) => coefficient);
    const added = fresh.map(({ coefficient }) => coefficient);
    const { note, side } = totals(now, [...now, ...added], tolerance);
    return {
      problems,
      title: t.create.found(fresh.length),
      rows: fresh.map(({ line, name, coefficient }) => ({
        line,
        name,
        detail: `${withComma(coefficient)} %`,
      })),
      note: sentences(note, already > 0 ? t.create.already(already) : null),
      warning:
        side === "above"
          ? sentences(t.create.above, units.length > 0 ? t.create.lowerFirst : null)
          : null,
      action: t.create.action(fresh.length),
    };
  };
}

export function reviewUpdate(units: Units, tolerance: string | null) {
  const find = unitLookup(units);
  return (rows: readonly CsvRow[]): CsvReview => {
    const { items, problems } = readUnits(rows, (tower, number) => {
      const unit = find(tower, number);
      if (typeof unit !== "string") {
        return { unit };
      }
      return number === "" ? unit : `${unit} ${t.update.useCreate}`;
    });
    const changes = items.filter(
      ({ unit, coefficient }) => toMillionths(unit.coefficient) !== toMillionths(coefficient),
    );
    if (changes.length === 0) {
      return {
        problems,
        title: t.update.noChange,
        rows: [],
        note: t.update.noChangeNote,
        warning: null,
        action: null,
      };
    }
    const next = new Map(changes.map(({ unit, coefficient }) => [unit.id, coefficient]));
    const { note, side } = totals(
      units.map(({ coefficient }) => coefficient),
      units.map(({ id, coefficient }) => next.get(id) ?? coefficient),
      tolerance,
    );
    return {
      problems,
      title: t.update.found(changes.length),
      rows: changes.map(({ line, name, unit, coefficient }) => ({
        line,
        name,
        detail: t.update.change(withComma(unit.coefficient), withComma(coefficient)),
      })),
      note,
      warning: side === null ? null : t.update[side],
      action: t.update.action(changes.length),
    };
  };
}

/** The units as they are today, to change the coefficients in a spreadsheet. */
export function coefficientRows(units: Units): readonly (readonly string[])[] {
  return inOrder(units).map(({ tower, number, coefficient }) => [
    tower,
    number,
    withComma(coefficient),
  ]);
}
