/**
 * Reading in the browser the CSV the backend will read, with its own rules (`unit_csv.py`,
 * `items_csv.py`): UTF-8, an exact header, one row per line. It exists to show what the file says
 * before it is sent; the backend stays the truth.
 *
 * The backend takes commas only, and a spreadsheet in Spanish saves `;` between the columns, `,`
 * in the decimals and the day first in the dates. The app turns such a file into the one the
 * backend reads (decided by the author 2026-12-30). A file with commas is never touched: there a
 * decimal comma would be a guess.
 */
import { texts as t } from "./texts";

export interface CsvColumn {
  /** Its name in the header, which the backend fixes. */
  readonly key: string;
  readonly name: string;
  /** What goes in it, in words. */
  readonly what: string;
  /** How a cell that a spreadsheet in Spanish wrote is read. */
  readonly fromSheet?: (cell: string) => string;
}

export interface CsvRow {
  /** Counted from 1, the header: the number the spreadsheet shows beside the row. */
  readonly line: number;
  readonly cells: readonly string[];
}

export interface RowProblem {
  readonly line: number;
  readonly message: string;
}

export interface CsvReading {
  /** Why nothing could be read, or null. */
  readonly unreadable: "encoding" | "header" | "empty" | null;
  readonly rows: readonly CsvRow[];
  readonly problems: readonly RowProblem[];
  /** What to send instead of the file, or null when the file goes as it is. */
  readonly rewritten: string | null;
}

/** "0,425" as "0.425"; anything else stays for the check to refuse. */
export function decimalDot(cell: string): string {
  return cell.trim().replace(/^(\d+),(\d+)$/, "$1.$2");
}

/** "5/12/2026" as "2026-12-05", the day first; anything else stays for the check to refuse. */
export function isoDate(cell: string): string {
  const match = /^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/.exec(cell.trim());
  if (match === null) {
    return cell.trim();
  }
  const [, day = "", month = "", year = ""] = match;
  return `${year}-${month.padStart(2, "0")}-${day.padStart(2, "0")}`;
}

/**
 * A cell that starts like this is run as a formula when a spreadsheet opens the file. An
 * apostrophe before it makes it text; it is taken away when the file comes back.
 */
const FORMULA = /^'*[=+\-@]/;

/**
 * Characters nobody sees, which the backend and the browser do not treat alike: a name with one
 * would look like another unit. A tab is only a space.
 */
const HIDDEN = /[^\P{Cc}\t]|\uFEFF/u;

type Separator = "," | ";";

/** One cell and what ends it: in quotes, where a quote is written twice, or as it is. */
const CELLS: Record<Separator, RegExp> = {
  ",": /(?:"((?:[^"]|"")*)"|((?:[^",][^,]*)?))(,|$)/y,
  ";": /(?:"((?:[^"]|"")*)"|((?:[^";][^;]*)?))(;|$)/y,
};

/** The cells of a line, or null when a quote does not close in it. */
function cellsOf(line: string, separator: Separator): readonly string[] | null {
  const cell = CELLS[separator];
  cell.lastIndex = 0;
  const cells: string[] = [];
  for (;;) {
    const match = cell.exec(line);
    if (match === null) {
      return null;
    }
    cells.push(match[1]?.replaceAll('""', '"') ?? match[2] ?? "");
    if (match[3] === "") {
      return cells;
    }
  }
}

function write(cells: readonly string[], separator: Separator): string {
  return cells
    .map((cell) =>
      cell.includes(separator) || cell.includes('"') ? `"${cell.replaceAll('"', '""')}"` : cell,
    )
    .join(separator);
}

/** What separates the columns of a file with this header, or null when it is another header. */
function separatorOf(header: string, columns: readonly CsvColumn[]): Separator | null {
  const expected = columns.map(({ key }) => key).join();
  const separators: readonly Separator[] = [",", ";"];
  return (
    separators.find(
      (separator) =>
        cellsOf(header, separator)
          ?.map((cell) => cell.trim().toLowerCase())
          .join() === expected,
    ) ?? null
  );
}

function unreadable(why: CsvReading["unreadable"]): CsvReading {
  return { unreadable: why, rows: [], problems: [], rewritten: null };
}

/** The text of the file without its byte order mark, or null when it is not UTF-8. */
function textOf(content: BufferSource): string | null {
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(content);
  } catch {
    return null;
  }
}

export function readCsv(content: BufferSource, columns: readonly CsvColumn[]): CsvReading {
  const text = textOf(content);
  if (text === null) {
    return unreadable("encoding");
  }
  const [header = "", ...lines] = text.split(/\r?\n/);
  const separator = separatorOf(header, columns);
  if (separator === null) {
    return unreadable("header");
  }
  const fromSheet = separator === ";";
  const rows: CsvRow[] = [];
  const problems: RowProblem[] = [];
  for (const [index, line] of lines.entries()) {
    const number = index + 2;
    const cells = cellsOf(line, separator);
    if (cells === null) {
      // Where the next row starts is a guess from here on.
      problems.push({ line: number, message: t.openQuote });
      break;
    }
    // A spreadsheet writes the rows it was left with below the data as separators alone.
    if (line === "" || (fromSheet && cells.every((cell) => cell.trim() === ""))) {
      continue;
    }
    if (HIDDEN.test(line)) {
      problems.push({ line: number, message: t.hidden });
      continue;
    }
    if (cells.length !== columns.length) {
      problems.push({ line: number, message: t.columnCount(cells.length, columns.length) });
      continue;
    }
    rows.push({
      line: number,
      cells: fromSheet
        ? cells.map((cell, column) => {
            const plain = FORMULA.test(cell) ? cell.replace(/^'/, "") : cell;
            return columns[column]?.fromSheet?.(plain) ?? plain;
          })
        : cells,
    });
  }
  if (rows.length === 0 && problems.length === 0) {
    return unreadable("empty");
  }
  return {
    unreadable: null,
    rows,
    problems,
    rewritten: fromSheet ? commaCsv(columns, rows) : null,
  };
}

/** The rows as the backend reads them, each on the line it had. */
function commaCsv(columns: readonly CsvColumn[], rows: readonly CsvRow[]): string {
  const lines = [
    write(
      columns.map(({ key }) => key),
      ",",
    ),
  ];
  for (const { line, cells } of rows) {
    while (lines.length < line - 1) {
      lines.push("");
    }
    lines.push(write(cells, ","));
  }
  return `${lines.join("\n")}\n`;
}

/** A file to download: the byte order mark and the `;` make a Spanish Excel open it in columns. */
export function sheetCsv(
  columns: readonly CsvColumn[],
  rows: readonly (readonly string[])[],
): string {
  const texts = rows.map((cells) => cells.map((cell) => (FORMULA.test(cell) ? `'${cell}` : cell)));
  const lines = [columns.map(({ key }) => key), ...texts].map((cells) => write(cells, ";"));
  return `\uFEFF${lines.join("\r\n")}\r\n`;
}

/** Splits the rows into what they say and what is wrong with them; a check answers one or other. */
export function checkRows<Item extends object>(
  rows: readonly CsvRow[],
  check: (cells: readonly string[], line: number) => Item | string,
): {
  readonly items: readonly (Item & { readonly line: number })[];
  readonly problems: readonly RowProblem[];
} {
  const items: (Item & { readonly line: number })[] = [];
  const problems: RowProblem[] = [];
  for (const { line, cells } of rows) {
    const result = check(cells, line);
    if (typeof result === "string") {
      problems.push({ line, message: result });
    } else {
      items.push({ ...result, line });
    }
  }
  return { items, problems };
}
