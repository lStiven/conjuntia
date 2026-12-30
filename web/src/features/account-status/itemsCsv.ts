/**
 * What a file of outstanding items would do, told before it is sent. The rules are the backend's
 * (`items_csv.py`, `item.py`), repeated only to say in Spanish what it would refuse; its answer
 * is the truth.
 */
import type { ItemKind, UnitResponse } from "../../api/generated/model";
import { checkRows, isoDate, type CsvColumn, type CsvRow } from "../../components/csv-card/csv";
import type { CsvReview } from "../../components/csv-card/task";
import { cellText, towerAndNumber, PLACE_COLUMNS, unitLookup, unitName } from "../communities";
import { dayOf } from "./dates";
import { texts } from "./texts";

const t = texts.files;
const REASON_MAX = 200;

export const OPEN_COLUMNS: readonly CsvColumn[] = [
  ...PLACE_COLUMNS,
  { key: "kind", ...t.open.columns.kind },
  { key: "reason", ...t.open.columns.reason },
  { key: "incurred_on", ...t.open.columns.date, fromSheet: isoDate },
];
export const CLOSE_COLUMNS: readonly CsvColumn[] = [
  ...PLACE_COLUMNS,
  { key: "kind", ...t.close.columns.kind },
];

const isKind = (value: string): value is ItemKind => Object.hasOwn(texts.kinds, value);

function readKind(cell: string): { readonly kind: ItemKind } | string {
  const kind = cell.toLowerCase();
  if (isKind(kind)) {
    return { kind };
  }
  return cell === "" ? t.errors.noKind : t.errors.kind(cell);
}

function reasonError(reason: string): string | null {
  if (reason === "") {
    return t.errors.noReason;
  }
  return Array.from(reason).length > REASON_MAX ? t.errors.longReason : null;
}

function dateError(date: string, today: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) {
    return t.errors.date(date);
  }
  const day = new Date(`${date}T00:00:00Z`);
  // "2026-02-30" is read as March 2: a day that does not come back the same does not exist.
  if (Number.isNaN(day.getTime()) || !day.toISOString().startsWith(date)) {
    return t.errors.noDay(date);
  }
  return date > today ? t.errors.future(date) : null;
}

/** `today` is the day in Bogotá, which is what an empty date means. */
export function reviewOpen(units: readonly UnitResponse[], today: string) {
  const find = unitLookup(units);
  return (rows: readonly CsvRow[]): CsvReview => {
    const { items, problems } = checkRows(rows, (cells) => {
      const [tower, number, kindCell, reason, dateCell] = cells.map(cellText);
      const unit = find(tower ?? "", number ?? "");
      if (typeof unit === "string") {
        return unit;
      }
      const kind = readKind(kindCell ?? "");
      if (typeof kind === "string") {
        return kind;
      }
      const date = dateCell === undefined || dateCell === "" ? today : dateCell;
      return reasonError(reason ?? "") ?? dateError(date, today) ?? { unit, ...kind, date };
    });
    return {
      problems,
      title: t.open.found(items.length),
      rows: items.map(({ line, unit, kind, date }) => ({
        line,
        name: unitName(unit.tower, unit.number),
        detail: `${texts.kinds[kind]} · ${dayOf(date)}`,
      })),
      note: null,
      warning: null,
      action: t.open.action(items.length),
    };
  };
}

export function reviewClose(units: readonly UnitResponse[]) {
  const find = unitLookup(units);
  return (rows: readonly CsvRow[]): CsvReview => {
    const { items, problems } = checkRows(rows, (cells) => {
      const [tower, number, kindCell] = cells.map(cellText);
      const unit = find(tower ?? "", number ?? "");
      if (typeof unit === "string") {
        return unit;
      }
      // With no kind, the backend closes everything the unit has open.
      const kind = kindCell === undefined || kindCell === "" ? { kind: null } : readKind(kindCell);
      return typeof kind === "string" ? kind : { unit, ...kind };
    });
    const count = new Set(items.map(({ unit }) => unit.id)).size;
    const whole = new Set(items.filter(({ kind }) => kind === null).map(({ unit }) => unit.id));
    return {
      problems,
      title: t.close.found(count),
      rows: items.map(({ line, unit, kind }) => ({
        line,
        name: unitName(unit.tower, unit.number),
        detail: kind === null ? t.close.all : texts.kinds[kind],
      })),
      note: null,
      warning:
        whole.size > 0 ? `${t.close.everything(whole.size)} ${t.close.final}` : t.close.final,
      action: t.close.action(count),
    };
  };
}

/** The unit a line of the sent file was about: the backend answers with the line alone. */
export function unitOnLine(rows: readonly CsvRow[], line: number): string {
  const cells = rows.find((row) => row.line === line)?.cells;
  return cells === undefined
    ? t.close.line(line)
    : towerAndNumber(cellText(cells[0]), cellText(cells[1]));
}

/** An example of each kind. No tower is called like that, so nothing is recorded if it stays. */
export function openTemplate(today: string): readonly (readonly string[])[] {
  return Object.keys(texts.kinds).map((kind) => [
    t.example.tower,
    "101",
    kind,
    t.example.reason,
    today,
  ]);
}

export function closeTemplate(): readonly (readonly string[])[] {
  return [...Object.keys(texts.kinds), ""].map((kind) => [t.example.tower, "101", kind]);
}
