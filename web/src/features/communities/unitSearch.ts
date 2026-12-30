/** What says which unit one is: enough to look for it and to name it. */
export interface UnitPlace {
  readonly id: string;
  readonly tower: string;
  readonly number: string;
}

const collator = new Intl.Collator("es-CO", { numeric: true });

/** By tower and then by number, "101" before "1001". */
export function inOrder<Unit extends UnitPlace>(units: readonly Unit[]): readonly Unit[] {
  return units.toSorted(
    (a, b) => collator.compare(a.tower, b.tower) || collator.compare(a.number, b.number),
  );
}

/** Each tower of the units once, "2" before "10"; `""` stands for the units that have none. */
export function towersOf(units: readonly UnitPlace[]): readonly string[] {
  return [...new Set(units.map((unit) => unit.tower))].toSorted(collator.compare);
}

/** "Torre B", but "Bloque 3" as it is: a name with a word of its own needs none before it. */
export function towerName(tower: string): string {
  return /\p{L}{3}/u.test(tower) ? tower : `Torre ${tower}`;
}

/** A unit as the screens name it. */
export function unitName(tower: string, number: string): string {
  return tower === "" ? `Unidad ${number}` : `${towerName(tower)}, apto ${number}`;
}

/** The same, short enough to go in a list: "Torre B 504". */
export function towerAndNumber(tower: string, number: string): string {
  return tower === "" ? `Unidad ${number}` : `${towerName(tower)} ${number}`;
}

/** How the numbers are written here: the first, one from the middle and the last. */
export function examplesOf(units: readonly UnitPlace[]): readonly string[] {
  const numbers = [...new Set(units.map((unit) => unit.number))].toSorted(collator.compare);
  const picked = [numbers[0], numbers[Math.floor(numbers.length / 2)], numbers.at(-1)];
  return [...new Set(picked.filter((number) => number !== undefined))];
}

/** Said with a unit but not part of its name; whole or half typed they narrow nothing. */
const FILLERS = ["torre", "bloque", "interior", "apartamento", "apto", "casa", "unidad", "numero"];

/** The runs of letters and of digits, without accents or capitals: "Torre B-504" is three. */
function wordsOf(value: string): readonly string[] {
  const plain = value.normalize("NFD").replaceAll(/\p{M}/gu, "").toLocaleLowerCase("es-CO");
  return plain.match(/\d+|\p{L}+/gu) ?? [];
}

type Compare = (part: string, word: string) => boolean;
const starts: Compare = (part, word) => part.startsWith(word);
const equals: Compare = (part, word) => part === word;

/** Whether each word finds a part of its own, in any order. */
function fits(parts: readonly string[], words: readonly string[], compare: Compare): boolean {
  const [word, ...rest] = words;
  return (
    word === undefined ||
    parts.some(
      (part, index) => compare(part, word) && fits(parts.toSpliced(index, 1), rest, compare),
    )
  );
}

/**
 * The units that what was typed may mean: tower and number in any order, with or without spaces
 * ("B 504", "504 b", "torre b 504"). `exact` are the ones it names whole, which come first.
 */
export function searchUnits<Unit extends UnitPlace>(
  units: readonly Unit[],
  typed: string,
): { readonly found: readonly Unit[]; readonly exact: readonly Unit[] } {
  if (typed.trim() === "") {
    return { found: units, exact: [] };
  }
  const written = wordsOf(typed);
  if (written.length === 0) {
    return { found: [], exact: [] };
  }
  const known = units.map((unit) => ({
    unit,
    parts: [...wordsOf(unit.tower), ...wordsOf(unit.number)],
  }));
  const words = written.filter(
    (word) =>
      known.some(({ parts }) => parts.some((part) => starts(part, word))) ||
      !FILLERS.some((filler) => starts(filler, word)),
  );
  const matching = (compare: Compare) =>
    known.filter(({ parts }) => fits(parts, words, compare)).map(({ unit }) => unit);
  const exact = words.length === 0 ? [] : matching(equals);
  const whole = new Set(exact);
  return { found: [...exact, ...matching(starts).filter((unit) => !whole.has(unit))], exact };
}
