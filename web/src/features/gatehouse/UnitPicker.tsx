import { useId, useRef, useState, type KeyboardEvent } from "react";
import { useGateUnitsCommunitiesCommunityIdGateUnitsGet } from "../../api/generated/gatehouse/gatehouse";
import type { GateUnitResponse } from "../../api/generated/model";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { LoadFailure, Notice } from "./parts";
import { operateProblem } from "./problem";
import { texts } from "./texts";

const t = texts.form;

/** More buttons than this are slower to read than typing one more digit. */
const SHOWN = 12;

const fold = (value: string) => value.trim().toLocaleLowerCase("es-CO");

/** The unit someone goes to or leaves: the tower, then the number, with the thumb. */
export function UnitPicker({
  communityId,
  unit,
  onPick,
}: {
  communityId: string;
  unit: GateUnitResponse | null;
  onPick: (unit: GateUnitResponse | null) => void;
}) {
  const units = useGateUnitsCommunitiesCommunityIdGateUnitsGet(communityId);
  // What had the focus leaves the page when a unit is picked or changed: it goes to what took its place.
  const moved = useRef(false);
  const takeFocus = (element: HTMLElement | null) => {
    if (element !== null && moved.current) {
      moved.current = false;
      element.focus();
    }
  };
  const pick = (next: GateUnitResponse | null) => {
    moved.current = true;
    onPick(next);
  };

  return (
    <section className="panel" aria-label={t.unit}>
      {units.isPending && (
        <SkeletonStatus label={t.loadingUnits}>
          <div className="field" aria-hidden="true">
            {t.number}
            <Skeleton height="56px" />
          </div>
          <div className="unit-chips picker-chips" aria-hidden="true">
            {["a", "b", "c", "d", "e"].map((chip) => (
              <Skeleton key={chip} width="72px" height="48px" />
            ))}
          </div>
        </SkeletonStatus>
      )}
      {units.isLoadingError && (
        <LoadFailure problem={operateProblem(units.error)} onRetry={() => void units.refetch()} />
      )}
      {units.data?.length === 0 && <Notice shape="info">{t.noUnits}</Notice>}
      {units.data !== undefined && units.data.length > 0 && unit === null && (
        <Finder units={units.data} onPick={pick} takeFocus={takeFocus} />
      )}
      {unit !== null && (
        <div className="picked-unit">
          <div>
            <span className="muted">{t.unit}</span>
            <strong>{texts.unit(unit.tower, unit.number)}</strong>
          </div>
          <button ref={takeFocus} type="button" className="btn" onClick={() => pick(null)}>
            {t.changeUnit}
          </button>
        </div>
      )}
    </section>
  );
}

function Finder({
  units,
  onPick,
  takeFocus,
}: {
  units: readonly GateUnitResponse[];
  onPick: (unit: GateUnitResponse) => void;
  takeFocus: (element: HTMLElement | null) => void;
}) {
  const id = useId();
  const towers = [...new Set(units.map((unit) => unit.tower))];
  const [chosen, setChosen] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const tower = chosen ?? (towers.length === 1 ? towers[0] : undefined);
  const matches = units.filter(
    (unit) => unit.tower === tower && fold(unit.number).startsWith(fold(typed)),
  );
  const digits = units.every((unit) => /^\d+$/.test(unit.number));

  /** Enter chooses the unit typed whole, or the only one left; it never sends the form. */
  function onKey(event: KeyboardEvent) {
    if (event.key !== "Enter") {
      return;
    }
    event.preventDefault();
    const exact = matches.find((unit) => fold(unit.number) === fold(typed));
    const only = exact ?? (matches.length === 1 ? matches[0] : undefined);
    if (only !== undefined) {
      onPick(only);
    }
  }

  return (
    <>
      {towers.length > 1 && (
        <fieldset className="tower-choice">
          <legend>{t.tower}</legend>
          {towers.map((name) => (
            <label key={name}>
              <input
                type="radio"
                name={`${id}-tower`}
                checked={name === tower}
                onChange={() => setChosen(name)}
              />
              <span>{name}</span>
            </label>
          ))}
        </fieldset>
      )}
      {tower === undefined ? (
        <p className="muted">{t.pickTower}</p>
      ) : (
        <>
          <div className="field">
            <label htmlFor={id}>{t.number}</label>
            <input
              ref={takeFocus}
              id={id}
              className="door-number"
              value={typed}
              inputMode={digits ? "numeric" : "text"}
              autoComplete="off"
              onChange={(event) => setTyped(event.target.value)}
              onKeyDown={onKey}
            />
          </div>
          <ul className="unit-chips" aria-label={t.matches}>
            {matches.slice(0, SHOWN).map((unit) => (
              <li key={unit.id}>
                <button type="button" className="btn" onClick={() => onPick(unit)}>
                  {unit.number}
                </button>
              </li>
            ))}
          </ul>
          <output className="muted">
            {matches.length === 0 && t.noMatch}
            {matches.length > SHOWN && t.more(matches.length - SHOWN)}
          </output>
        </>
      )}
    </>
  );
}
