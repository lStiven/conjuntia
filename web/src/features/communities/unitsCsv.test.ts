import { describe, expect, it } from "vitest";
import type { CsvRow } from "../../components/csv-card/csv";
import { coefficientRows, reviewCreate, reviewUpdate } from "./unitsCsv";

const unit = (tower: string, number: string, coefficient: string) => ({
  id: `${tower}-${number}`,
  tower,
  number,
  coefficient,
  created_at: "2026-02-01T00:00:00Z",
});
const UNITS = [unit("A", "101", "60.000000"), unit("A", "102", "40.000000")];

/** The rows of a file, the first one on line 2. */
const rows = (...cells: readonly (readonly string[])[]): readonly CsvRow[] =>
  cells.map((row, index) => ({ line: index + 2, cells: row }));

describe("reviewing the units to create", () => {
  it("counts the new ones and says where the total goes", () => {
    const review = reviewCreate(
      [unit("A", "101", "60.000000")],
      "0.050",
    )(rows(["B", " 201 ", "15"], ["", "7", "25.000000"]));
    expect(review).toEqual({
      problems: [],
      title: "2 unidades nuevas",
      rows: [
        { line: 2, name: "Torre B, apto 201", detail: "15,000000 %" },
        { line: 3, name: "Unidad 7", detail: "25,000000 %" },
      ],
      note: "El total pasa de 60,000000 % a 100,000000 %.",
      warning: null,
      action: "Crear 2 unidades",
    });
  });

  it("leaves the ones that exist as they are, and says how many", () => {
    const review = reviewCreate(
      [unit("A", "101", "60.000000")],
      null,
    )(rows(["A", "101", "1"], ["B", "101", "10"]));
    expect(review.title).toBe("1 unidad nueva");
    expect(review.action).toBe("Crear 1 unidad");
    expect(review.rows.map(({ line }) => line)).toEqual([3]);
    expect(review.note).toBe(
      "El total pasa de 60,000000 % a 70,000000 %. 1 unidad del archivo ya existe y se deja igual.",
    );
  });

  it("offers nothing to send when all of them exist", () => {
    const review = reviewCreate(UNITS, null)(rows(["A", "101", "1"], ["A", "102", "1"]));
    expect(review.title).toBe("Todas las unidades del archivo ya existen");
    expect(review.rows).toEqual([]);
    expect(review.note).toContain("«Cambiar coeficientes»");
    expect(review.action).toBeNull();
    expect(review.warning).toBeNull();
  });

  it("warns that a total above 100 % may be refused, and how to make room for a tower", () => {
    const warning = reviewCreate(UNITS, "0.050")(rows(["B", "101", "0.051"])).warning;
    expect(warning).toContain("por encima de 100 %");
    expect(warning).toContain("baja primero los coeficientes");
    expect(reviewCreate(UNITS, "0.050")(rows(["B", "101", "0.050"])).warning).toBeNull();
  });

  it("gives an empty community its first total, with no units to lower", () => {
    const review = reviewCreate([], null)(rows(["A", "101", "100"], ["A", "102", "1"]));
    expect(review.note).toBe("El total queda en 101,000000 %.");
    expect(review.warning).toContain("por encima de 100 %");
    expect(review.warning).not.toContain("baja primero");
  });

  it("does not count a total it cannot read", () => {
    expect(reviewCreate([unit("A", "1", "?")], null)(rows(["B", "1", "1"]))).toMatchObject({
      note: null,
      warning: null,
      action: "Crear 1 unidad",
    });
  });

  it.each([
    [["B", " ", "1"], "falta el número."],
    [["B".repeat(51), "1", "1"], "la torre tiene más de 50 letras."],
    [["B", "1".repeat(51), "1"], "el número tiene más de 50 letras."],
    [["B", "1", ""], "falta el coeficiente."],
    [["B", "1", "0,425"], "el coeficiente «0,425» lleva coma. Escríbelo con punto: 0.425."],
    [["B", "1", "12,5"], "el coeficiente «12,5» lleva coma. Escríbelo con punto: 12.5."],
    [["B", "1", "a0,5"], "el coeficiente «a0,5» no es un número."],
    [["B", "1", "0,5 %"], "el coeficiente «0,5 %» no es un número."],
    [["B", "1", "a1"], "el coeficiente «a1» no es un número."],
    [["B", "1", "0.5 %"], "el coeficiente «0.5 %» no es un número."],
    [["B", "1", "0.1234567"], "el coeficiente «0.1234567» tiene más de seis decimales."],
    [["B", "1", "0"], "el coeficiente debe ser mayor que 0 y hasta 100."],
    [["B", "1", "100.000001"], "el coeficiente debe ser mayor que 0 y hasta 100."],
  ])("refuses %j", (cells, message) => {
    expect(reviewCreate(UNITS, null)(rows(cells)).problems).toEqual([{ line: 2, message }]);
  });

  it("takes the smallest and the largest coefficient, and the longest names", () => {
    const review = reviewCreate(
      [],
      null,
    )(rows(["B", "1", "0.000001"], ["B".repeat(50), "2".repeat(50), "100"]));
    expect(review.problems).toEqual([]);
  });

  it("refuses a unit written twice in the file, however it is spaced", () => {
    const review = reviewCreate([], null)(rows(["Torre  1", "2", "1"], ["Torre 1", " 2", "1"]));
    expect(review.problems).toEqual([{ line: 3, message: "repite la unidad de la fila 2." }]);
  });
});

describe("reviewing the coefficients to change", () => {
  it("shows the old and the new value of the ones that change", () => {
    const review = reviewUpdate(UNITS, null)(rows(["A", "101", "50"], ["A", "102", "40"]));
    expect(review).toEqual({
      problems: [],
      title: "1 coeficiente cambia",
      rows: [{ line: 2, name: "Torre A, apto 101", detail: "60,000000 % → 50,000000 %" }],
      note: "El total pasa de 100,000000 % a 90,000000 %.",
      warning: "El total queda por debajo de 100 % hasta que crees las unidades que faltan.",
      action: "Cambiar 1 coeficiente",
    });
  });

  it("says nothing of a total that stays at 100 %, or within the tolerance", () => {
    const even = rows(["A", "101", "55"], ["A", "102", "45"]);
    expect(reviewUpdate(UNITS, null)(even)).toMatchObject({
      title: "2 coeficientes cambian",
      warning: null,
    });
    expect(reviewUpdate(UNITS, "0.050")(rows(["A", "101", "59.96"])).warning).toBeNull();
  });

  it("warns that a total above 100 % may be refused", () => {
    expect(reviewUpdate(UNITS, null)(rows(["A", "101", "61"])).warning).toBe(
      "El total queda por encima de 100 %. Si pasa la tolerancia del conjunto, no se guardará nada.",
    );
  });

  it("offers nothing to send when nothing changes, however it is written", () => {
    expect(reviewUpdate(UNITS, null)(rows(["A", "101", "60.0"]))).toMatchObject({
      title: "Ningún coeficiente cambia",
      rows: [],
      note: "Las unidades del archivo ya tienen ese coeficiente.",
      warning: null,
      action: null,
    });
  });

  it("does not offer to create a unit when the row says no number", () => {
    expect(reviewUpdate(UNITS, null)(rows(["A", "", "1"])).problems).toEqual([
      { line: 2, message: "falta el número." },
    ]);
  });

  it("names a unit or a tower that is not there", () => {
    const { problems } = reviewUpdate(
      UNITS,
      null,
    )(rows(["A", "103", "1"], ["D", "101", "1"], ["Bloque 3", "101", "1"], ["", "9", "1"]));
    expect(problems.map(({ message }) => message)).toEqual([
      "la torre A no tiene la unidad 103. Para agregarla, usa «Crear unidades».",
      "la torre D no existe. Para agregarla, usa «Crear unidades».",
      "Bloque 3 no existe. Para agregarla, usa «Crear unidades».",
      "no hay una unidad 9 sin torre. Para agregarla, usa «Crear unidades».",
    ]);
  });
});

describe("the file with the coefficients of today", () => {
  it("has every unit in order, with the decimal comma of a spreadsheet in Spanish", () => {
    expect(coefficientRows([unit("A", "1001", "1.500000"), unit("A", "101", "0.400000")])).toEqual([
      ["A", "101", "0,400000"],
      ["A", "1001", "1,500000"],
    ]);
  });
});
