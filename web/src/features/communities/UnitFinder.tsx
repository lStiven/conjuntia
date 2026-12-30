import { useNavigate } from "@tanstack/react-router";
import { useRef, useState } from "react";
import { useDismiss } from "../../components/dismiss/useDismiss";
import { PHONE, useMediaQuery } from "../../components/panel-frame/useMediaQuery";
import { SidePanel } from "../../components/side-panel/SidePanel";
import { texts } from "./texts";
import type { UnitPlace } from "./unitSearch";
import { hintFor, Lens, SearchField, SearchResults } from "./UnitSearchParts";
import { useUnitSearch } from "./useUnitSearch";

const t = texts.finder;

/** Units on a page: what fits without scrolling (mockup "MC · 14"), in rows with no gap. */
const PAGE = { phone: 15, sheet: 18, wide: 24 } as const;

interface UnitFinderProps<Unit extends UnitPlace> {
  readonly communityId: string;
  readonly units: readonly Unit[];
  /** What choosing a unit does. Without it, the unit's own page opens. */
  readonly onPick?: (unit: Unit) => void;
}

function useOpenUnit(communityId: string) {
  const navigate = useNavigate();
  return (unit: UnitPlace) => {
    void navigate({
      to: "/c/$communityId/unidades/$unitId",
      params: { communityId, unitId: unit.id },
    });
  };
}

/** The units in the page itself (the Unidades screen). */
export function UnitBrowser<Unit extends UnitPlace>({ communityId, units }: UnitFinderProps<Unit>) {
  const phone = useMediaQuery(PHONE);
  const search = useUnitSearch(units, phone ? PAGE.phone : PAGE.wide);
  const open = useOpenUnit(communityId);
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="unit-browser">
      <SearchField units={units} search={search} onEnter={open} inputRef={input} />
      <SearchResults communityId={communityId} units={units} search={search} inputRef={input} />
    </div>
  );
}

/**
 * The way to one unit from any other screen: a field that also shows what there is to choose, for
 * whoever does not know how the towers and the numbers are written. On a phone it opens over the
 * whole screen, without the keyboard until the person asks for it; on a wider one, under the field.
 */
export function UnitFinder<Unit extends UnitPlace>(props: UnitFinderProps<Unit>) {
  return useMediaQuery(PHONE) ? <SheetFinder {...props} /> : <DropFinder {...props} />;
}

function SheetFinder<Unit extends UnitPlace>(props: UnitFinderProps<Unit>) {
  const [open, setOpen] = useState(false);
  const { units, onPick } = props;
  return (
    <>
      <button
        type="button"
        className="unit-trigger"
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
      >
        <Lens />
        <span>
          <span className="sr-only">{t.label}.</span> {hintFor(units)}
        </span>
      </button>
      {open && (
        <SidePanel title={t.label} closeLabel={t.close} onClose={() => setOpen(false)} full>
          <SheetBody
            {...props}
            {...(onPick !== undefined && {
              onPick: (unit: Unit) => {
                setOpen(false);
                onPick(unit);
              },
            })}
          />
        </SidePanel>
      )}
    </>
  );
}

function SheetBody<Unit extends UnitPlace>({ communityId, units, onPick }: UnitFinderProps<Unit>) {
  const search = useUnitSearch(units, PAGE.sheet);
  const open = useOpenUnit(communityId);
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="unit-browser">
      <SearchField units={units} search={search} onEnter={onPick ?? open} inputRef={input} />
      <SearchResults
        communityId={communityId}
        units={units}
        search={search}
        onPick={onPick}
        inputRef={input}
      />
    </div>
  );
}

function DropFinder<Unit extends UnitPlace>({ communityId, units, onPick }: UnitFinderProps<Unit>) {
  const [shown, setShown] = useState(false);
  const search = useUnitSearch(units, PAGE.wide);
  const open = useOpenUnit(communityId);
  const root = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  useDismiss(shown, root, input, () => setShown(false));
  function pick(unit: Unit) {
    if (onPick === undefined) {
      open(unit);
      return;
    }
    setShown(false);
    search.clear();
    input.current?.focus(); // the button pressed leaves with the list
    onPick(unit);
  }
  return (
    <div ref={root} className="unit-drop">
      <SearchField
        units={units}
        search={search}
        onEnter={pick}
        onAsk={() => setShown(true)}
        inputRef={input}
      />
      {shown && (
        <div className="unit-browser unit-drop-list">
          <SearchResults
            communityId={communityId}
            units={units}
            search={search}
            onPick={onPick === undefined ? undefined : pick}
            inputRef={input}
          />
        </div>
      )}
    </div>
  );
}
