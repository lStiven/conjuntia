import { Link, useParams } from "@tanstack/react-router";
import { useId, useState, type ReactNode } from "react";
import { useListGatesCommunitiesCommunityIdGatesGet } from "../../api/generated/gatehouse/gatehouse";
import type { GateResponse } from "../../api/generated/model";
import { useMyStandingCommunitiesCommunityIdMeGet } from "../../api/generated/residents/residents";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { NavIcon } from "../../components/panel-nav/NavIcon";
import { SidePanel } from "../../components/side-panel/SidePanel";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import "../communities/communities.css";
import { useChosenGate } from "./chosenGate";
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
import "./gatehouse.css";
import { DocumentSearch, LatestMovements } from "./Movements";
import { GateGlyph, LoadFailure, Notice } from "./parts";
import { operateProblem } from "./problem";
import { Scanner } from "./Scanner";
import { texts } from "./texts";

const t = texts.door;

/**
 * Screen 3.2, the door (mockup "MC · 11"): what "Portería" opens (author, 2026-12-23). First the
 * gate this device is at, then entries and exits, made for one hand on a phone.
 */
export function DoorPage() {
  const { communityId } = useParams({ from: "/c/$communityId/porteria/" });
  return <Doorway key={communityId} communityId={communityId} />;
}

function Doorway({ communityId }: { communityId: string }) {
  const gates = useListGatesCommunitiesCommunityIdGatesGet(communityId);
  const standing = useMyStandingCommunitiesCommunityIdMeGet(communityId);
  const [gate, choose] = useChosenGate(communityId, gates.data ?? []);
  const manages = standing.data?.permissions.includes("units.manage") === true;

  if (gate !== undefined && standing.data !== undefined) {
    return (
      <Door
        communityId={communityId}
        gate={gate}
        gates={gates.data ?? []}
        onGate={choose}
        manages={manages}
        reads={standing.data.read_only}
      />
    );
  }
  return (
    <DoorFrame>
      {gates.isPending && (
        <SkeletonStatus label={t.loading} className="panel">
          <Skeleton height="56px" />
          <Skeleton height="56px" />
        </SkeletonStatus>
      )}
      {gates.isLoadingError && (
        <LoadFailure problem={operateProblem(gates.error)} onRetry={() => void gates.refetch()} />
      )}
      {gates.data?.length === 0 && (
        <Notice shape="info">{manages ? texts.gates.emptyManager : texts.gates.emptyStaff}</Notice>
      )}
      {gates.data !== undefined && gates.data.length > 1 && (
        <section className="panel" aria-label={t.choose}>
          <h2>{t.choose}</h2>
          <GateChoice gates={gates.data} current={null} onPick={choose} />
        </section>
      )}
      {manages && gates.data !== undefined && <GatesLink communityId={communityId} />}
    </DoorFrame>
  );
}

function DoorFrame({ children }: { children: ReactNode }) {
  const heading = usePageHeading(t.title);
  return (
    <div className="units door-step">
      <h1 ref={heading} tabIndex={-1}>
        {t.title}
      </h1>
      {children}
    </div>
  );
}

function GatesLink({ communityId }: { communityId: string }) {
  return (
    <p className="crumb">
      <Link to="/c/$communityId/porteria/porterias" params={{ communityId }}>
        {t.seeGates}
      </Link>
    </p>
  );
}

function GateChoice({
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
      <ul className="gate-choice">
        {gates.map((gate) => (
          <li key={gate.id}>
            <button
              type="button"
              aria-current={gate.id === current ? "true" : undefined}
              onClick={() => onPick(gate.id)}
            >
              <GateGlyph />
              <strong>{gate.name}</strong>
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}

/**
 * Where the person is. A code lives only here, in memory, while it is being registered: never in
 * the address, the storage or a log.
 */
type Step =
  | { readonly at: "home" | "scan" | "search" | "sending" }
  | { readonly at: "form"; readonly kind: FormKind }
  | {
      readonly at: "document";
      readonly token: string;
      readonly document: string;
      readonly rejected: boolean;
    }
  | { readonly at: "done"; readonly receipt: Receipt }
  | { readonly at: "refused"; readonly failure: Failure; readonly attempt: Attempt };

/** A code sent to the backend, kept to send it again if no answer came. */
interface Attempt {
  readonly token: string;
  readonly document: string | null;
  /** The same code was already sent once and no answer came. */
  readonly afterLoss: boolean;
}

function codeCrossing(direction: Direction, gateId: string, attempt: Attempt): Crossing {
  const at = { gate_id: gateId, token: attempt.token };
  if (direction === "out") {
    return { direction, body: at, who: texts.receipt.codeOut };
  }
  const { document } = attempt;
  return { direction, body: document === null ? at : { ...at, document }, who: null };
}

interface DoorProps {
  readonly communityId: string;
  readonly gate: GateResponse;
  readonly gates: readonly GateResponse[];
  readonly onGate: (gateId: string) => void;
  readonly manages: boolean;
  /** A platform administrator who only reads: they see, they do not register. */
  readonly reads: boolean;
}

function Door({ communityId, gate, gates, onGate, manages, reads }: DoorProps) {
  const [direction, setDirection] = useState<Direction>("in");
  const [step, setStep] = useState<Step>({ at: "home" });
  const crossing = useCrossing(communityId, gate);
  const home = () => setStep({ at: "home" });
  const scan = () => setStep({ at: "scan" });
  const guest = () => setStep({ at: "form", kind: "guest" });

  function send(attempt: Attempt) {
    const { token, document } = attempt;
    setStep({ at: "sending" });
    crossing.mutate(codeCrossing(direction, gate.id, attempt), {
      onSuccess: (receipt) => setStep({ at: "done", receipt }),
      onError: (error) => {
        const failure = failureOf(error);
        setStep(
          failure.kind === "rejected" && document !== null
            ? { at: "document", token, document, rejected: true }
            : { at: "refused", failure, attempt },
        );
      },
      onSettled: () => crossing.reset(), // nothing keeps the code once it is answered
    });
  }

  function onRead(token: string) {
    if (direction === "in") {
      setStep({ at: "document", token, document: "", rejected: false });
    } else {
      send({ token, document: null, afterLoss: false });
    }
  }

  switch (step.at) {
    case "home":
      return (
        <DoorHome
          communityId={communityId}
          gate={gate}
          gates={gates}
          onGate={onGate}
          manages={manages}
          reads={reads}
          direction={direction}
          onDirection={setDirection}
          onScan={scan}
          onForm={(kind) => setStep({ at: "form", kind })}
          onSearch={() => setStep({ at: "search" })}
        />
      );
    case "scan":
      return (
        <Scanner direction={direction} onRead={onRead} onWithoutCode={guest} onCancel={home} />
      );
    case "document":
      return (
        <DocumentStep
          initial={step.document}
          rejected={step.rejected}
          onRegister={(document) => send({ token: step.token, document, afterLoss: false })}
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
    case "form":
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
    // `default` only so the function always returns (consistent-return); the step is "search".
    case "search":
    default:
      return <DocumentSearch communityId={communityId} onHome={home} />;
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
  communityId,
  gate,
  gates,
  onGate,
  manages,
  reads,
  direction,
  onDirection,
  onScan,
  onForm,
  onSearch,
}: DoorProps & {
  readonly direction: Direction;
  readonly onDirection: (direction: Direction) => void;
  readonly onScan: () => void;
  readonly onForm: (kind: FormKind) => void;
  readonly onSearch: () => void;
}) {
  const id = useId();
  const [choosing, setChoosing] = useState(false);
  const entering = direction === "in";
  return (
    <DoorFrame>
      {gates.length > 1 ? (
        <button
          type="button"
          className="door-gate"
          aria-haspopup="dialog"
          onClick={() => setChoosing(true)}
        >
          <span className="muted">{t.here}</span>
          <strong>
            {gate.name} <NavIcon name="down" />
          </strong>
          <span className="sr-only">. {t.change}</span>
        </button>
      ) : (
        <p className="door-gate">
          <span className="muted">{t.here}</span> <strong>{gate.name}</strong>
        </p>
      )}
      <LatestMovements communityId={communityId} gateId={gate.id} onSearch={onSearch} />
      {manages && <GatesLink communityId={communityId} />}
      {reads ? (
        <Notice shape="info">{t.readOnly}</Notice>
      ) : (
        <div className="door-end">
          <fieldset className="door-direction">
            <legend className="sr-only">{t.direction}</legend>
            {(["in", "out"] as const).map((way) => (
              <label key={way}>
                <input
                  type="radio"
                  name={`${id}-direction`}
                  checked={way === direction}
                  onChange={() => onDirection(way)}
                />
                <span>{t[way]}</span>
              </label>
            ))}
          </fieldset>
          <button type="button" className="door-scan" onClick={onScan}>
            <svg viewBox="0 0 64 64" aria-hidden="true">
              <path d="M6 20V10a4 4 0 0 1 4-4h10M44 6h10a4 4 0 0 1 4 4v10M58 44v10a4 4 0 0 1-4 4H44M20 58H10a4 4 0 0 1-4-4V44" />
              <path d="M19 19h10v10H19zM35 19h10v10H35zM19 35h10v10H19zM35 35h4v4h-4zM41 41h4v4h-4z" />
            </svg>
            <strong>{t.scan}</strong> <small>{entering ? t.scanIn : t.scanOut}</small>
          </button>
          <div className="door-two">
            <button type="button" className="btn" onClick={() => onForm("guest")}>
              <NavIcon name="phone" />
              {entering ? t.guestIn : t.guestOut}
            </button>
            <button type="button" className="btn" onClick={() => onForm("resident")}>
              <NavIcon name="users" />
              {t.resident}
            </button>
          </div>
        </div>
      )}
      {choosing && (
        <SidePanel
          title={t.choose}
          closeLabel={t.close}
          onClose={() => setChoosing(false)}
          sheet
          footer={
            <button type="button" className="btn" onClick={() => setChoosing(false)}>
              {t.close}
            </button>
          }
        >
          <GateChoice
            gates={gates}
            current={gate.id}
            onPick={(gateId) => {
              onGate(gateId);
              setChoosing(false);
            }}
          />
        </SidePanel>
      )}
    </DoorFrame>
  );
}
