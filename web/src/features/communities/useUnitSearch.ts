import { useState } from "react";
import { inOrder, searchUnits, towersOf, type UnitPlace } from "./unitSearch";

interface Asked {
  readonly typed: string;
  /** `null` is every tower, `""` the units that have none. */
  readonly tower: string | null;
  readonly page: number;
}

const EVERYTHING: Asked = { typed: "", tower: null, page: 0 };

/** What is being looked for among the units, and the page of the answer on screen. */
export function useUnitSearch<Unit extends UnitPlace>(units: readonly Unit[], pageSize: number) {
  const [asked, setAsked] = useState(EVERYTHING);
  const { typed, tower } = asked;
  const { found, exact } = searchUnits(inOrder(units), typed);
  const here = (list: readonly Unit[]) =>
    tower === null ? list : list.filter((unit) => unit.tower === tower);
  const inTower = here(found);
  const whole = here(exact);
  const lastPage = Math.max(0, Math.ceil(inTower.length / pageSize) - 1);
  const page = Math.min(asked.page, lastPage);

  return {
    typed,
    tower,
    towers: towersOf(units),
    page,
    lastPage,
    from: page * pageSize,
    shown: inTower.slice(page * pageSize, (page + 1) * pageSize),
    total: inTower.length,
    /** Found, but in a tower other than the chosen one. */
    elsewhere: inTower.length === 0 && found.length > 0,
    /** The one unit Enter may open: the only one typed whole, or the only one left. */
    only: whole.length === 1 ? whole[0] : inTower.length === 1 ? inTower[0] : undefined,
    type: (value: string) => setAsked({ typed: value, tower, page: 0 }),
    choose: (value: string | null) => setAsked({ typed, tower: value, page: 0 }),
    turn: (to: number) => setAsked({ typed, tower, page: Math.min(Math.max(to, 0), lastPage) }),
    clear: () => setAsked(EVERYTHING),
  };
}

export type UnitSearch<Unit extends UnitPlace> = ReturnType<typeof useUnitSearch<Unit>>;
