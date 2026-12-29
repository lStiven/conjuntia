import { useState } from "react";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { NavIcon } from "../../components/panel-nav/NavIcon";
import { AtGate, GateFrame, GatesLink, type Place } from "./AtGate";
import { DocumentStep, ReceiptStep, RefusedStep } from "./CodeSteps";
import {
  failureOf,
  useCrossing,
  type Crossing,
  type Direction,
  type Failure,
  type Receipt,
} from "./crossing";
import { CrossingForm, type FormKind } from "./CrossingForm";
import { LatestMovements } from "./Movements";
import { Notice, Segments, Swap } from "./parts";
import { Scanner } from "./Scanner";
import { ShortCodeStep, type TypedCode } from "./ShortCodeStep";
import { texts } from "./texts";

const t = texts.door;

/**
 * Screen 3.2, the door (mockup "MC · 11"): what "Portería" opens (author, 2026-12-23). First the
 * gate this device is at, then entries and exits, made for one hand on a phone.
 */
export function DoorPage() {
  return <AtGate title={t.title}>{(place) => <Door {...place} />}</AtGate>;
}

/**
 * Where the person is. A code lives only here, in memory, while it is being registered: never in
 * the address, the storage or a log.
 */
type Step =
  | { readonly at: "home" | "scan" | "sending" }
  | { readonly at: "form"; readonly kind: FormKind }
  | { readonly at: "type"; readonly refused: TypedCode | null }
  | {
      readonly at: "document";
      readonly code: Code;
      readonly document: string;
      readonly rejected: boolean;
    }
  | { readonly at: "done"; readonly receipt: Receipt }
  | { readonly at: "refused"; readonly failure: Failure; readonly attempt: Attempt };

/** The visitor's code or pass, read by the camera or typed by hand. */
type Code =
  | { readonly by: "camera"; readonly token: string }
  | { readonly by: "hand"; readonly typed: TypedCode };

/** A code sent to the backend, kept to send it again if no answer came. */
interface Attempt {
  readonly code: Code;
  readonly document: string | null;
  /** The same code was already sent once and no answer came. */
  readonly afterLoss: boolean;
}

function codeCrossing(direction: Direction, gateId: string, attempt: Attempt): Crossing {
  const { code } = attempt;
  const at =
    code.by === "camera"
      ? { gate_id: gateId, token: code.token }
      : { gate_id: gateId, unit_id: code.typed.unit.id, short_code: code.typed.digits };
  if (direction === "out") {
    return { direction, body: at, who: texts.receipt.codeOut };
  }
  const { document } = attempt;
  return { direction, body: document === null ? at : { ...at, document }, who: null };
}

function Door(place: Place) {
  const { communityId, gate } = place;
  const [direction, setDirection] = useState<Direction>("in");
  const [step, setStep] = useState<Step>({ at: "home" });
  const crossing = useCrossing(communityId);
  const home = () => setStep({ at: "home" });
  const scan = () => setStep({ at: "scan" });
  const guest = () => setStep({ at: "form", kind: "guest" });

  function send(attempt: Attempt) {
    const { code, document } = attempt;
    setStep({ at: "sending" });
    crossing.mutate(codeCrossing(direction, gate.id, attempt), {
      onSuccess: (receipt) => setStep({ at: "done", receipt }),
      onError: (error) => {
        const failure = failureOf(error);
        if (failure.kind === "rejected" && document !== null) {
          setStep({ at: "document", code, document, rejected: true });
        } else if (failure.kind === "not-found" && code.by === "hand") {
          setStep({ at: "type", refused: code.typed });
        } else {
          setStep({ at: "refused", failure, attempt });
        }
      },
      onSettled: () => crossing.reset(), // nothing keeps the code once it is answered
    });
  }

  function onCode(code: Code) {
    if (direction === "in") {
      setStep({ at: "document", code, document: "", rejected: false });
    } else {
      send({ code, document: null, afterLoss: false });
    }
  }

  switch (step.at) {
    case "home":
      return (
        <DoorHome
          place={place}
          direction={direction}
          onDirection={setDirection}
          onScan={scan}
          onForm={(kind) => setStep({ at: "form", kind })}
        />
      );
    case "scan":
      return (
        <Scanner
          direction={direction}
          onRead={(token) => onCode({ by: "camera", token })}
          onType={() => setStep({ at: "type", refused: null })}
          onCancel={home}
        />
      );
    case "type":
      return (
        <ShortCodeStep
          communityId={communityId}
          direction={direction}
          refused={step.refused}
          onTyped={(typed) => onCode({ by: "hand", typed })}
          onWithoutCode={guest}
          onCancel={home}
        />
      );
    case "document":
      return (
        <DocumentStep
          title={step.code.by === "camera" ? texts.code.title : texts.code.typed}
          initial={step.document}
          rejected={step.rejected}
          onRegister={(document) => send({ code: step.code, document, afterLoss: false })}
          onCancel={home}
        />
      );
    case "sending":
      return <Sending />;
    case "done":
      return (
        <ReceiptStep receipt={step.receipt} gateName={gate.name} onNext={scan} onHome={home} />
      );
    case "refused":
      return (
        <RefusedStep
          failure={step.failure}
          direction={direction}
          afterLoss={step.attempt.afterLoss}
          onRetry={() => send({ ...step.attempt, afterLoss: true })}
          onWithoutCode={guest}
          onHome={home}
        />
      );
    // `default` only so the function always returns (consistent-return); the step is "form".
    case "form":
    default:
      return (
        <CrossingForm
          communityId={communityId}
          gate={gate}
          kind={step.kind}
          direction={direction}
          onDone={(receipt) => setStep({ at: "done", receipt })}
          onCancel={home}
        />
      );
  }
}

function Sending() {
  const heading = usePageHeading(texts.register.sending);
  return (
    <section className="door-full door-cam door-sending">
      <h1 ref={heading} tabIndex={-1}>
        {texts.register.sending}
      </h1>
    </section>
  );
}

function DoorHome({
  place,
  direction,
  onDirection,
  onScan,
  onForm,
}: {
  readonly place: Place;
  readonly direction: Direction;
  readonly onDirection: (direction: Direction) => void;
  readonly onScan: () => void;
  readonly onForm: (kind: FormKind) => void;
}) {
  const { communityId, gate, manages, reads } = place;
  const at = direction === "in" ? 0 : 1;
  return (
    <GateFrame title={t.title} place={place}>
      <LatestMovements communityId={communityId} gateId={gate.id} />
      {manages && <GatesLink communityId={communityId} />}
      {reads ? (
        <Notice shape="info">{t.readOnly}</Notice>
      ) : (
        <div className="door-end door-actions">
          <Segments
            legend={t.direction}
            options={[
              ["in", t.in],
              ["out", t.out],
            ]}
            value={direction}
            onChange={onDirection}
          />
          <button type="button" className="door-scan" onClick={onScan}>
            <svg viewBox="0 0 64 64" aria-hidden="true">
              <path d="M6 20V10a4 4 0 0 1 4-4h10M44 6h10a4 4 0 0 1 4 4v10M58 44v10a4 4 0 0 1-4 4H44M20 58H10a4 4 0 0 1-4-4V44" />
              <path d="M19 19h10v10H19zM35 19h10v10H35zM19 35h10v10H19zM35 35h4v4h-4zM41 41h4v4h-4z" />
            </svg>
            <strong>{t.scan}</strong>{" "}
            <small>
              <Swap texts={[t.scanIn, t.scanOut]} at={at} />
            </small>
          </button>
          <div className="door-two">
            <button type="button" className="btn" onClick={() => onForm("guest")}>
              <NavIcon name="phone" />
              <Swap texts={[t.guestIn, t.guestOut]} at={at} />
            </button>
            <button type="button" className="btn" onClick={() => onForm("resident")}>
              <NavIcon name="users" />
              {t.resident}
            </button>
          </div>
        </div>
      )}
    </GateFrame>
  );
}
