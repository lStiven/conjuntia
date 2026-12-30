import { describe, expect, it } from "vitest";
import { checkRows, decimalDot, isoDate, readCsv, sheetCsv, type CsvColumn } from "./csv";

const COLUMNS: readonly CsvColumn[] = [
  { key: "tower", name: "Torre", what: "" },
  { key: "number", name: "Número", what: "" },
  { key: "coefficient", name: "Coeficiente", what: "", fromSheet: decimalDot },
];

const bytes = (text: string) => new TextEncoder().encode(text);
const read = (text: string) => readCsv(bytes(text), COLUMNS);

describe("readCsv", () => {
  it("reads a comma file by its lines, and leaves it to be sent as it is", () => {
    expect(read("tower,number,coefficient\r\nB,504,0.4\r\n\r\n,7,1\r\n")).toEqual({
      unreadable: null,
      rows: [
        { line: 2, cells: ["B", "504", "0.4"] },
        { line: 4, cells: ["", "7", "1"] },
      ],
      problems: [],
      rewritten: null,
    });
  });

  it("turns the semicolons and decimal commas of a Spanish Excel into what the backend reads", () => {
    const reading = read(
      '\uFEFFTower;NUMBER; coefficient\r\nB;504;0,425\r\n;;\r\n"Torre ""Sol"", etapa 1";7;1.5\r\n',
    );
    expect(reading.rows).toEqual([
      { line: 2, cells: ["B", "504", "0.425"] },
      { line: 4, cells: ['Torre "Sol", etapa 1', "7", "1.5"] },
    ]);
    // The empty row stays as an empty line, so a line the backend names is the person's own.
    expect(reading.rewritten).toBe(
      'tower,number,coefficient\nB,504,0.425\n\n"Torre ""Sol"", etapa 1",7,1.5\n',
    );
  });

  it("does not guess what a comma means in a comma file", () => {
    expect(read('tower,number,coefficient\nB,504,"0,425"\n').rows).toEqual([
      { line: 2, cells: ["B", "504", "0,425"] },
    ]);
  });

  it.each([
    ["another header", "torre,numero,coeficiente\nB,504,1\n"],
    ["a missing column", "tower,number\nB,504\n"],
    ["no text at all", ""],
  ])("refuses %s", (_, text) => {
    expect(read(text)).toMatchObject({ unreadable: "header", rows: [] });
  });

  it("refuses a file with a header and nothing under it", () => {
    expect(read("tower;number;coefficient\n;;\n\n").unreadable).toBe("empty");
  });

  it("refuses a file that is not UTF-8, as Excel's plain CSV with an accent", () => {
    const latin = new Uint8Array([...bytes("tower;number;coefficient\nJard"), 0xed, 0x6e]);
    expect(readCsv(latin, COLUMNS).unreadable).toBe("encoding");
  });

  it("names the rows with columns missing or left over, and reads the others", () => {
    const { rows, problems } = read("tower,number,coefficient\nB,504\nB,505,1\nB,506,0,4\n");
    expect(rows).toEqual([{ line: 3, cells: ["B", "505", "1"] }]);
    expect(problems).toEqual([
      { line: 2, message: "tiene 2 columnas y deben ser 3." },
      { line: 4, message: "tiene 4 columnas y deben ser 3." },
    ]);
  });

  it.each(['"B\n2",504,1', '"B"2,504,1', '"B,504,1'])(
    "stops at a cell it cannot tell the end of: %j",
    (row) => {
      const { rows, problems } = read(`tower,number,coefficient\nA,1,1\n${row}\nC,1,1\n`);
      expect(rows).toEqual([{ line: 2, cells: ["A", "1", "1"] }]);
      expect(problems).toHaveLength(1);
      expect(problems[0]).toMatchObject({ line: 3 });
      expect(problems[0]?.message).toContain("comillas");
    },
  );
});

describe("the values a Spanish Excel rewrites", () => {
  it.each([
    ["0,425", "0.425"],
    [" 100,0 ", "100.0"],
    ["0.425", "0.425"],
    ["1.088,93", "1.088,93"],
    ["", ""],
  ])("reads the decimal %j as %j", (cell, value) => {
    expect(decimalDot(cell)).toBe(value);
  });

  it.each([
    ["5/12/2026", "2026-12-05"],
    [" 05-01-2027 ", "2027-01-05"],
    ["2026-12-05", "2026-12-05"],
    ["5/12/26", "5/12/26"],
    ["", ""],
  ])("reads the date %j as %j, day first", (cell, value) => {
    expect(isoDate(cell)).toBe(value);
  });
});

describe("sheetCsv", () => {
  it("writes a file a Spanish Excel opens in columns, and that is read back the same", () => {
    const rows = [
      ["B; etapa 2", "504", "0,425000"],
      ['La "Sol"', "7", "1"],
    ];
    const text = sheetCsv(COLUMNS, rows);
    expect(text).toBe(
      '\uFEFFtower;number;coefficient\r\n"B; etapa 2";504;0,425000\r\n"La ""Sol""";7;1\r\n',
    );
    expect(read(text).rows.map(({ cells }) => cells)).toEqual([
      ["B; etapa 2", "504", "0.425000"],
      ['La "Sol"', "7", "1"],
    ]);
  });
});

const numberOf = ([cell = ""]: readonly string[]) =>
  cell === "" ? "falta el número." : { number: cell };

describe("checkRows", () => {
  it("parts the rows that say something from the ones with an error, each with its line", () => {
    const rows = [
      { line: 2, cells: ["a"] },
      { line: 5, cells: [""] },
    ];
    expect(checkRows(rows, numberOf)).toEqual({
      items: [{ line: 2, number: "a" }],
      problems: [{ line: 5, message: "falta el número." }],
    });
  });
});
