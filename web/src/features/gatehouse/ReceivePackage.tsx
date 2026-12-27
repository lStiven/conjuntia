import { useId, useState, type SubmitEvent } from "react";
import { useReceivePackageCommunitiesCommunityIdGatePackagesPost } from "../../api/generated/gatehouse/gatehouse";
import type { GateResponse, GateUnitResponse } from "../../api/generated/model";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { Notice, ProblemNotice } from "./parts";
import { receiveProblem } from "./problem";
import { texts } from "./texts";
import { UnitPicker } from "./UnitPicker";

const t = texts.receive;
const DESCRIPTION_MAX_LENGTH = 100;

/** "Recibir paquete" (mockup "MC · 11"): the unit and what arrived; the backend tells the unit. */
export function ReceivePackage({
  communityId,
  gate,
  onSaved,
  onSettled,
  onCancel,
}: {
  communityId: string;
  gate: GateResponse;
  onSaved: (unitName: string) => void;
  onSettled: () => void;
  onCancel: () => void;
}) {
  const id = useId();
  const heading = usePageHeading(t.title);
  const [unit, setUnit] = useState<GateUnitResponse | null>(null);
  const [description, setDescription] = useState("");
  const [missing, setMissing] = useState<keyof typeof t.missing | null>(null);
  const reception = useReceivePackageCommunitiesCommunityIdGatePackagesPost();

  function edited() {
    setMissing(null);
    reception.reset();
  }
  function describe(words: string) {
    edited();
    setDescription(words);
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    const written = description.trim();
    if (unit === null || written === "") {
      setMissing(unit === null ? "unit" : "description");
      return;
    }
    reception.mutate(
      { communityId, data: { gate_id: gate.id, unit_id: unit.id, description: written } },
      { onSuccess: () => onSaved(texts.unit(unit.tower, unit.number)), onSettled },
    );
  }

  return (
    <form className="door-step" onSubmit={submit} noValidate>
      <header className="units-head">
        <h1 ref={heading} tabIndex={-1}>
          {t.title}
        </h1>
        <p>{t.lead(gate.name)}</p>
      </header>
      {/* While it is being sent nothing changes: what is confirmed is what was sent. */}
      <fieldset className="door-fields" disabled={reception.isPending}>
        <UnitPicker
          communityId={communityId}
          unit={unit}
          onPick={(picked) => {
            edited();
            setUnit(picked);
          }}
        />
        <section className="panel">
          <div className="field">
            <label htmlFor={id}>{t.what}</label>
            <input
              id={id}
              value={description}
              maxLength={DESCRIPTION_MAX_LENGTH}
              autoComplete="off"
              aria-invalid={missing === "description"}
              aria-describedby={`${id}-note`}
              onChange={(event) => describe(event.target.value)}
            />
            <span id={`${id}-note`} className="muted">
              {t.whatNote}
            </span>
          </div>
          <ul className="unit-chips" aria-label={t.quick}>
            {t.usual.map((words) => (
              <li key={words}>
                <button type="button" className="btn" onClick={() => describe(words)}>
                  {words}
                </button>
              </li>
            ))}
          </ul>
        </section>
      </fieldset>
      {missing !== null && (
        <Notice shape="bad" alert>
          {t.missing[missing]}
        </Notice>
      )}
      {reception.error !== null && <ProblemNotice problem={receiveProblem(reception.error)} />}
      <div className="door-end">
        <button type="submit" className="btn main door-big" disabled={reception.isPending}>
          {reception.isPending ? t.saving : t.save}
        </button>
        <button type="button" className="btn" disabled={reception.isPending} onClick={onCancel}>
          {texts.register.cancel}
        </button>
      </div>
    </form>
  );
}
