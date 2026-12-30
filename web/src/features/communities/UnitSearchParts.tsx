import { Link } from "@tanstack/react-router";
import { useId, type RefObject } from "react";
import { texts } from "./texts";
import { examplesOf, towerName, towersOf, type UnitPlace } from "./unitSearch";
import type { UnitSearch } from "./useUnitSearch";
import "./unit-search.css";

const t = texts.finder;

const LENS = "M10.5 4a6.5 6.5 0 1 0 0 13a6.5 6.5 0 0 0 0-13zM15.5 15.5L20 20";
const CROSS = "M6 6l12 12M18 6L6 18";

export function LineIcon({ d }: { d: string }) {
  return (
    <svg className="line-icon" viewBox="0 0 24 24" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

export function Lens() {
  return <LineIcon d={LENS} />;
}

/** How to look for a unit here, with one that exists: "Torre o número, ej.: B 504". */
export function hintFor(units: readonly UnitPlace[]): string {
  const example = units[Math.floor(units.length / 2)];
  if (example === undefined) {
    return t.label;
  }
  const { tower, number } = example;
  return towersOf(units).length > 1 && tower !== ""
    ? t.hintTower(`${tower} ${number}`)
    : t.hintNumber(number);
}

/** The one field: tower and number together, in any order. Enter opens the unit when it is one. */
export function SearchField<Unit extends UnitPlace>({
  units,
  search,
  onEnter,
  onAsk,
  inputRef,
}: {
  units: readonly Unit[];
  search: UnitSearch<Unit>;
  onEnter: (unit: Unit) => void;
  /** The person starts to look: by typing, by pressing the field or with the down arrow. */
  onAsk?: () => void;
  inputRef: RefObject<HTMLInputElement | null>;
}) {
  return (
    <div className="unit-search">
      <Lens />
      <input
        ref={inputRef}
        type="search"
        aria-label={t.label}
        placeholder={hintFor(units)}
        autoComplete="off"
        enterKeyHint="search"
        value={search.typed}
        onClick={onAsk}
        onChange={(event) => {
          search.type(event.target.value);
          onAsk?.();
        }}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown") {
            onAsk?.();
          }
          if (event.key === "Enter" && search.only !== undefined) {
            // The focus moves to a button, which this same press of the key would press.
            event.preventDefault();
            onEnter(search.only);
          }
        }}
      />
      {search.typed !== "" && (
        <button
          type="button"
          aria-label={t.erase}
          onClick={() => {
            search.type("");
            inputRef.current?.focus(); // this button leaves with the text
          }}
        >
          <LineIcon d={CROSS} />
        </button>
      )}
    </div>
  );
}

/** The towers, the units as buttons to press and the pages: what there is, seen without typing. */
export function SearchResults<Unit extends UnitPlace>({
  communityId,
  units,
  search,
  onPick,
  inputRef,
}: {
  communityId: string;
  units: readonly Unit[];
  search: UnitSearch<Unit>;
  /** Without it, each unit is a link to its own page. */
  onPick?: ((unit: Unit) => void) | undefined;
  inputRef: RefObject<HTMLInputElement | null>;
}) {
  const { towers, tower, shown, total, page, lastPage, from } = search;
  return (
    <>
      {towers.length > 1 && <TowerChoice towers={towers} chosen={tower} onChoose={search.choose} />}
      {total === 0 ? (
        <Nothing units={units} search={search} inputRef={inputRef} />
      ) : (
        <>
          <ul className={lastPage > 0 ? "unit-tiles paged" : "unit-tiles"} aria-label={t.units}>
            {shown.map((unit) => {
              const name = <TileName unit={unit} withTower={towers.length > 1 && tower === null} />;
              return (
                <li key={unit.id}>
                  {onPick === undefined ? (
                    <Link
                      to="/c/$communityId/unidades/$unitId"
                      params={{ communityId, unitId: unit.id }}
                      className="unit-tile"
                    >
                      {name}
                    </Link>
                  ) : (
                    <button type="button" className="unit-tile" onClick={() => onPick(unit)}>
                      {name}
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
          <div className="unit-pages">
            {lastPage > 0 && (
              <PageButton
                label={t.previous}
                d="M15 5l-7 7 7 7"
                ended={page === 0}
                onTurn={() => search.turn(page - 1)}
              />
            )}
            <output className="muted">
              {lastPage > 0 ? t.range(from + 1, from + shown.length, total) : t.count(total)}
            </output>
            {lastPage > 0 && (
              <PageButton
                label={t.next}
                d="M9 5l7 7-7 7"
                ended={page === lastPage}
                onTurn={() => search.turn(page + 1)}
              />
            )}
          </div>
        </>
      )}
    </>
  );
}

/** `aria-disabled`, not `disabled`: the button keeps the focus when it reaches the last page. */
function PageButton({
  label,
  d,
  ended,
  onTurn,
}: {
  label: string;
  d: string;
  ended: boolean;
  onTurn: () => void;
}) {
  return (
    <button type="button" className="btn" aria-label={label} aria-disabled={ended} onClick={onTurn}>
      <LineIcon d={d} />
    </button>
  );
}

function TowerChoice({
  towers,
  chosen,
  onChoose,
}: {
  towers: readonly string[];
  chosen: string | null;
  onChoose: (tower: string | null) => void;
}) {
  const name = useId();
  return (
    <fieldset className="tower-row">
      <legend className="sr-only">{t.tower}</legend>
      {[null, ...towers].map((tower) => (
        <label key={tower === null ? "all" : `=${tower}`}>
          <input
            type="radio"
            name={name}
            checked={tower === chosen}
            onChange={() => onChoose(tower)}
          />
          <span>{tower === null ? t.allTowers : tower === "" ? t.noTower : towerName(tower)}</span>
        </label>
      ))}
    </fieldset>
  );
}

/** Short on the screen; read aloud, the name carries what the short one leaves out. */
function TileName({ unit, withTower }: { unit: UnitPlace; withTower: boolean }) {
  const { tower, number } = unit;
  if (tower === "") {
    return (
      <>
        <span className="sr-only">{t.unit}</span> {number}
      </>
    );
  }
  const full = towerName(tower);
  return withTower ? (
    <>
      {full !== tower && <span className="sr-only">{t.tower}</span>} {tower} {number}
    </>
  ) : (
    <>
      <span className="sr-only">{full}</span> {number}
    </>
  );
}

function Nothing<Unit extends UnitPlace>({
  units,
  search,
  inputRef,
}: {
  units: readonly Unit[];
  search: UnitSearch<Unit>;
  inputRef: RefObject<HTMLInputElement | null>;
}) {
  const { elsewhere, tower, towers } = search;
  const named = towers.filter((name) => name !== "");
  return (
    <div className="unit-nothing">
      <output>
        <strong>
          {elsewhere && tower !== null
            ? tower === ""
              ? t.notWithoutTower
              : t.notInTower(towerName(tower))
            : t.nothing(search.typed.trim())}
        </strong>
        <span className="muted">
          {elsewhere ? t.elsewhere : t.howTheyAre(named, examplesOf(units))}
        </span>
      </output>
      <button
        type="button"
        className="btn"
        onClick={() => {
          if (elsewhere) {
            search.choose(null);
          } else {
            search.clear();
          }
          inputRef.current?.focus(); // this button leaves with the notice
        }}
      >
        {elsewhere ? t.searchEverywhere : t.showAll}
      </button>
    </div>
  );
}
