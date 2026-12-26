import { useId, useState, type SubmitEvent } from "react";
import type { GateUnitResponse } from "../../api/generated/model";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import type { Direction } from "./crossing";
import { Notice } from "./parts";
import { texts } from "./texts";
import { UnitPicker } from "./UnitPicker";

const t = texts.shortCode;
const LENGTH = 6;

/** A code typed by hand: it only means something with its unit. */
export interface TypedCode {
  readonly unit: GateUnitResponse;
  readonly digits: string;
}

type Problem = "unit" | "digits" | "unknown";

/** "Escribir el código" (author, 2026-12-24): the way in and out when the camera is no use. */
export function ShortCodeStep({
  communityId,
  direction,
  refused,
  onTyped,
  onWithoutCode,
  onCancel,
}: {
  communityId: string;
  direction: Direction;
  /** What the backend did not recognise, to correct it without typing it all again. */
  refused: TypedCode | null;
  onTyped: (typed: TypedCode) => void;
  onWithoutCode: () => void;
  onCancel: () => void;
}) {
  const id = useId();
  const heading = usePageHeading(t.title);
  const [unit, setUnit] = useState(refused?.unit ?? null);
  const [digits, setDigits] = useState(refused?.digits ?? "");
  const [problem, setProblem] = useState<Problem | null>(refused === null ? null : "unknown");

  function submit(event: SubmitEvent) {
    event.preventDefault();
    if (unit === null) {
      setProblem("unit");
    } else if (digits.length === LENGTH) {
      onTyped({ unit, digits });
    } else {
      setProblem("digits");
    }
  }

  return (
    <form className="door-step" onSubmit={submit} noValidate>
      <header className="units-head">
        <h1 ref={heading} tabIndex={-1}>
          {t.title}
        </h1>
        <p>{t.lead}</p>
      </header>
      <UnitPicker
        communityId={communityId}
        unit={unit}
        onPick={(picked) => {
          setProblem(null);
          setUnit(picked);
        }}
      />
      {unit !== null && (
        <div className="panel field">
          <label htmlFor={id}>{t.code}</label>
          <input
            id={id}
            className="door-number"
            value={digits}
            inputMode="numeric"
            autoComplete="off"
            aria-invalid={problem !== null}
            aria-describedby={`${id}-note`}
            onChange={(event) => {
              setProblem(null);
              setDigits(event.target.value.replaceAll(/\D/g, "").slice(0, LENGTH));
            }}
          />
          <span id={`${id}-note`} className="muted">
            {t.note}
          </span>
        </div>
      )}
      {problem !== null && (
        <Notice shape="bad" alert>
          {t.problems[problem]}
        </Notice>
      )}
      <div className="door-end">
        <button type="submit" className="btn main door-big">
          {direction === "in" ? t.next : texts.register.out}
        </button>
        <button type="button" className="btn" onClick={onWithoutCode}>
          {direction === "in" ? texts.door.guestIn : texts.door.guestOut}
        </button>
        <button type="button" className="btn" onClick={onCancel}>
          {texts.register.cancel}
        </button>
      </div>
    </form>
  );
}
