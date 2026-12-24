import { useId, useRef, useState } from "react";
import type { GateResponse } from "../../api/generated/model";
import { useDismiss } from "../../components/dismiss/useDismiss";
import { NavIcon } from "../../components/panel-nav/NavIcon";
import { texts } from "./texts";

const t = texts.door;

/** The gates to choose from; the one the device is at carries the mark. */
export function GateChoice({
  gates,
  current,
  onPick,
}: {
  gates: readonly GateResponse[];
  current: string | null;
  onPick: (gateId: string) => void;
}) {
  return (
    <>
      <p className="muted">{t.chooseNote}</p>
      <ul className="gate-choice" aria-label={t.choose}>
        {gates.map((gate) => (
          <li key={gate.id}>
            <button
              type="button"
              aria-current={gate.id === current ? "true" : undefined}
              onClick={() => onPick(gate.id)}
            >
              <span>{gate.name}</span>
              <NavIcon name="check" />
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}

/**
 * The gate the device is at, and the way to change it: the list unfolds from the name itself and
 * folds back into it, without covering the screen (author, 2026-12-24). A lone gate is plain
 * text, so nothing looks like a button and is not one.
 */
export function GateSwitcher({
  gate,
  gates,
  onGate,
}: {
  gate: GateResponse;
  gates: readonly GateResponse[];
  onGate: (gateId: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const listId = useId();
  useDismiss(open, root, button, () => setOpen(false));

  if (gates.length < 2) {
    return (
      <p className="door-gate">
        <span className="muted">{t.here}</span> <strong>{gate.name}</strong>
      </p>
    );
  }
  return (
    <div className="gate-switcher" ref={root}>
      <button
        ref={button}
        type="button"
        className="door-gate"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen(!open)}
      >
        <span className="muted">{t.here}</span>
        <strong>
          {/* A new key per gate: the new name comes in, so the change is seen where it matters. */}
          <span key={gate.id} className="gate-name">
            {gate.name}
          </span>{" "}
          <NavIcon name="down" />
        </strong>
        <span className="sr-only">. {t.change}</span>
      </button>
      <div id={listId} className="gate-pop" hidden={!open}>
        <GateChoice
          gates={gates}
          current={gate.id}
          onPick={(gateId) => {
            onGate(gateId);
            setOpen(false);
            button.current?.focus();
          }}
        />
      </div>
    </div>
  );
}
