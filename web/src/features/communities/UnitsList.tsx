import { Link } from "@tanstack/react-router";
import { useRef, useState, type RefObject } from "react";
import type { UnitResponse } from "../../api/generated/model";
import { StateShape } from "../../components/shapes";
import { withComma } from "./coefficient";
import { texts as t } from "./texts";
import { filterUnits, towersOf, type UnitFilter } from "./unitSearch";

const EVERYTHING: UnitFilter = { tower: null, number: "" };

/** The community's units, narrowed by tower and number over the list the screen already has. */
export function UnitsList({
  communityId,
  units,
}: {
  communityId: string;
  units: readonly UnitResponse[];
}) {
  const [filter, setFilter] = useState(EVERYTHING);
  const number = useRef<HTMLInputElement>(null);
  const shown = filterUnits(units, filter);
  const narrowed = filter.tower !== null || filter.number.trim() !== "";

  return (
    <div className="panel">
      <div className="panel-head">
        <h2 id="units-list">{t.list.title}</h2>
        <output className="muted">
          {narrowed ? t.units.countOf(shown.length, units.length) : t.units.count(units.length)}
        </output>
      </div>
      {units.length === 0 ? (
        <p className="notice info">
          <StateShape shape="info" />
          <span>{t.units.empty}</span>
        </p>
      ) : (
        <>
          <Filter
            towers={towersOf(units)}
            filter={filter}
            onChange={setFilter}
            numberRef={number}
          />
          {shown.length === 0 ? (
            <>
              <p className="notice info">
                <StateShape shape="info" />
                <span>{t.list.noMatch}</span>
              </p>
              <div className="actions">
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    setFilter(EVERYTHING);
                    number.current?.focus(); // this button leaves with the notice
                  }}
                >
                  {t.list.showAll}
                </button>
              </div>
            </>
          ) : (
            <UnitsTable communityId={communityId} units={shown} />
          )}
        </>
      )}
    </div>
  );
}

function Filter({
  towers,
  filter,
  onChange,
  numberRef,
}: {
  towers: readonly string[];
  filter: UnitFilter;
  onChange: (filter: UnitFilter) => void;
  numberRef: RefObject<HTMLInputElement | null>;
}) {
  return (
    <div className="unit-filter">
      {towers.length > 1 && (
        <label className="field">
          {t.list.tower}
          {/* A tower travels with "=" before it, so the units with no tower are not "every". */}
          <select
            value={filter.tower === null ? "" : `=${filter.tower}`}
            onChange={(event) => {
              const { value } = event.target;
              onChange({ ...filter, tower: value === "" ? null : value.slice(1) });
            }}
          >
            <option value="">{t.list.allTowers}</option>
            {towers.map((tower) => (
              <option key={tower} value={`=${tower}`}>
                {tower === "" ? t.list.noTower : tower}
              </option>
            ))}
          </select>
        </label>
      )}
      <label className="field">
        {t.list.number}
        <input
          ref={numberRef}
          type="search"
          value={filter.number}
          onChange={(event) => onChange({ ...filter, number: event.target.value })}
        />
      </label>
    </div>
  );
}

function UnitsTable({
  communityId,
  units,
}: {
  communityId: string;
  units: readonly UnitResponse[];
}) {
  return (
    // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a scrollable area must be reachable by keyboard (WCAG 2.1.1)
    <section className="table-wrap" aria-labelledby="units-list" tabIndex={0}>
      <table>
        <caption className="sr-only">{t.list.caption}</caption>
        <thead>
          <tr>
            <th scope="col">{t.list.tower}</th>
            <th scope="col">{t.list.number}</th>
            <th scope="col" className="num">
              {t.list.coefficient}
            </th>
          </tr>
        </thead>
        <tbody>
          {units.map((unit) => (
            <tr key={unit.id} className="row-link">
              <td>{unit.tower}</td>
              <td>
                <Link
                  to="/c/$communityId/unidades/$unitId"
                  params={{ communityId, unitId: unit.id }}
                  aria-label={t.list.open(unit.tower, unit.number)}
                >
                  {unit.number}
                </Link>
              </td>
              <td className="num">{withComma(unit.coefficient)} %</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
