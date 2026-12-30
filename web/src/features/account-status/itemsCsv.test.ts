import { describe, expect, it } from "vitest";
import type { CsvRow } from "../../components/csv-card/csv";
import { reviewClose, reviewOpen, unitOnLine } from "./itemsCsv";

const unit = (tower: string, number: string) => ({
  id: `${tower}-${number}`,
  tower,
  number,
  coefficient: "1.000000",
  created_at: "2026-02-01T00:00:00Z",
});
const UNITS = [unit("A", "101"), unit("B", "504"), unit("", "7")];
const TODAY = "2026-12-30";

/** The rows of a file, the first one on line 2. */
const rows = (...cells: readonly (readonly string[])[]): readonly CsvRow[] =>
  cells.map((row, index) => ({ line: index + 2, cells: row }));

describe("reviewing the items to open", () => {
  const review = reviewOpen(UNITS, TODAY);

  it("says what each row records, today when it has no date", () => {
    expect(
      review(
        rows(
          ["A", " 101", "administration_fee", "Diciembre", "2026-12-05"],
          ["B", "504", " FINE ", "Ruido", ""],
        ),
      ),
    ).toEqual({
      problems: [],
      title: "2 pendientes para registrar",
      rows: [
        { line: 2, name: "Torre A, apto 101", detail: "Cuota de administración · 5 dic 2026" },
        { line: 3, name: "Torre B, apto 504", detail: "Multa · 30 dic 2026" },
      ],
      note: null,
      warning: null,
      action: "Registrar 2 pendientes",
    });
  });

  it("says one in the singular, and takes today and the longest reason", () => {
    expect(review(rows(["", "7", "other", ` ${"a".repeat(200)} `, TODAY]))).toMatchObject({
      problems: [],
      title: "1 pendiente para registrar",
      action: "Registrar 1 pendiente",
    });
  });

  it.each([
    [["B", "", "fine", "x", ""], "falta el número."],
    [["B", "1503", "fine", "x", ""], "la torre B no tiene la unidad 1503."],
    [["D", "101", "fine", "x", ""], "la torre D no existe."],
    [["B", "504", "", "x", ""], "falta el tipo. Escribe administration_fee, fine u other."],
    [
      ["B", "504", "multa", "x", ""],
      "el tipo «multa» no existe. Escribe administration_fee, fine u other.",
    ],
    [["B", "504", "fine", " ", ""], "falta el motivo."],
    [["B", "504", "fine", "a".repeat(201), ""], "el motivo tiene más de 200 letras."],
    [
      ["B", "504", "fine", "x", "5/12/26"],
      "la fecha «5/12/26» no se entiende. Escríbela así: 2026-12-05.",
    ],
    [
      ["B", "504", "fine", "x", "el 2026-12-05"],
      "la fecha «el 2026-12-05» no se entiende. Escríbela así: 2026-12-05.",
    ],
    [
      ["B", "504", "fine", "x", "2026-12-05 8:00"],
      "la fecha «2026-12-05 8:00» no se entiende. Escríbela así: 2026-12-05.",
    ],
    [["B", "504", "fine", "x", "2026-13-05"], "la fecha 2026-13-05 no existe."],
    [["B", "504", "fine", "x", "2026-02-30"], "la fecha 2026-02-30 no existe."],
    [["B", "504", "fine", "x", "2026-12-31"], "la fecha 2026-12-31 es posterior a hoy."],
  ])("refuses %j", (cells, message) => {
    expect(review(rows(cells)).problems).toEqual([{ line: 2, message }]);
  });
});

describe("reviewing the items to close", () => {
  const review = reviewClose(UNITS);

  it("counts the units, and warns about the ones that close everything", () => {
    expect(
      review(rows(["A", "101", "fine"], ["A", "101", "other"], ["B", "504", ""], ["", "7", " "])),
    ).toEqual({
      problems: [],
      title: "3 unidades para cerrar pendientes",
      rows: [
        { line: 2, name: "Torre A, apto 101", detail: "Multa" },
        { line: 3, name: "Torre A, apto 101", detail: "Otro" },
        { line: 4, name: "Torre B, apto 504", detail: "Todos" },
        { line: 5, name: "Unidad 7", detail: "Todos" },
      ],
      note: null,
      warning:
        "En 2 unidades se cierran todos los pendientes, porque la fila no dice el tipo. Un pendiente cerrado no se vuelve a abrir.",
      action: "Cerrar pendientes de 3 unidades",
    });
  });

  it("always says that closing is not undone", () => {
    expect(review(rows(["A", "101", "fine"]))).toMatchObject({
      title: "1 unidad para cerrar pendientes",
      warning: "Un pendiente cerrado no se vuelve a abrir.",
      action: "Cerrar pendientes de 1 unidad",
    });
  });

  it.each([
    [["B", "", ""], "falta el número."],
    [["D", "101", ""], "la torre D no existe."],
    [["B", "504", "multa"], "el tipo «multa» no existe. Escribe administration_fee, fine u other."],
  ])("refuses %j", (cells, message) => {
    expect(review(rows(cells)).problems).toEqual([{ line: 2, message }]);
  });
});

describe("naming the unit of a line the backend answers", () => {
  it("uses the row that was sent, and the line when it is not there", () => {
    const sent = rows([" B", "504", ""]);
    expect(unitOnLine(sent, 2)).toBe("Torre B 504");
    expect(unitOnLine(sent, 9)).toBe("fila 9");
  });
});
