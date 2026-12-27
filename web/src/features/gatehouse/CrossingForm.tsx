import { useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useId, useState, type SubmitEvent } from "react";
import { getUnitResidentsCommunitiesCommunityIdUnitsUnitIdResidentsGetQueryKey } from "../../api/generated/gatehouse/gatehouse";
import type { GateResponse, GateUnitResponse, ResidentResponse } from "../../api/generated/model";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import {
  DOCUMENT,
  commonWords,
  failureOf,
  useCrossing,
  type Crossing,
  type Direction,
  type Failure,
  type Receipt,
} from "./crossing";
import { Notice } from "./parts";
import { PersonChoice } from "./PersonChoice";
import { texts } from "./texts";
import { UnitPicker } from "./UnitPicker";

const t = texts.form;
const NAME_MAX_LENGTH = 100;

/** Who crosses without a code: a visitor (by intercom, or leaving with their document) or a resident. */
export type FormKind = "guest" | "resident";

const TITLES = {
  guest: {
    in: { title: t.guestIn, lead: t.guestInLead, rejected: t.rejected.guestIn },
    out: { title: t.guestOut, lead: t.guestOutLead, rejected: t.rejected.guestOut },
  },
  resident: {
    in: { title: t.residentIn, lead: t.residentLead, rejected: t.rejected.residentIn },
    out: { title: t.residentOut, lead: t.residentLead, rejected: t.rejected.residentOut },
  },
} as const;

interface Draft {
  readonly unit: GateUnitResponse | null;
  readonly person: ResidentResponse | null;
  readonly name: string;
  readonly document: string;
}

const EMPTY: Draft = { unit: null, person: null, name: "", document: "" };

type Missing = keyof typeof t.missing;

/** The draft as a request, or the first thing it lacks. */
function crossingOf(
  kind: FormKind,
  direction: Direction,
  gateId: string,
  draft: Draft,
): Crossing | Missing {
  const { unit, person } = draft;
  const name = draft.name.trim();
  const document = draft.document.trim();
  if (unit === null) {
    return "unit";
  }
  const at = { gate_id: gateId, unit_id: unit.id };
  if (kind === "resident") {
    return person === null
      ? "person"
      : { direction, body: { ...at, person_id: person.person_id }, who: person.full_name };
  }
  if (direction === "in" && person === null) {
    return "authoriser";
  }
  if (direction === "in" && name === "") {
    return "name";
  }
  if (!DOCUMENT.test(document)) {
    return "document";
  }
  return direction === "in" && person !== null
    ? {
        direction,
        body: { ...at, visitor_name: name, document, authorised_by: person.person_id },
        who: name,
      }
    : { direction: "out", body: { ...at, document }, who: texts.receipt.guestOut };
}

/**
 * Screen 3.2 without a code (mockup "MC · 11"). A refusal is told here, beside what was typed,
 * so nothing is typed twice.
 */
export function CrossingForm({
  communityId,
  gate,
  kind,
  direction,
  onDone,
  onCancel,
}: {
  communityId: string;
  gate: GateResponse;
  kind: FormKind;
  direction: Direction;
  onDone: (receipt: Receipt) => void;
  onCancel: () => void;
}) {
  const id = useId();
  const queryClient = useQueryClient();
  const words = TITLES[kind][direction];
  const heading = usePageHeading(words.title);
  const [draft, setDraft] = useState(EMPTY);
  const [missing, setMissing] = useState<Missing | null>(null);
  const crossing = useCrossing(communityId);
  const names = kind === "resident" || direction === "in";

  function change(part: Partial<Draft>) {
    setMissing(null);
    crossing.reset();
    setDraft({ ...draft, ...part });
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    const next = crossingOf(kind, direction, gate.id, draft);
    if (typeof next === "string") {
      setMissing(next);
      return;
    }
    crossing.mutate(next, {
      onSuccess: onDone,
      onError: () => {
        // Whoever lives there, or may authorise, can have changed since the list was read.
        void queryClient.invalidateQueries({
          queryKey: getUnitResidentsCommunitiesCommunityIdUnitsUnitIdResidentsGetQueryKey(
            communityId,
            next.body.unit_id ?? "",
          ),
        });
      },
    });
  }

  return (
    <form className="door-step" onSubmit={submit} noValidate>
      <header className="units-head">
        <h1 ref={heading} tabIndex={-1}>
          {words.title}
        </h1>
        <p>{words.lead}</p>
      </header>
      {/* While it is being sent nothing changes: what is confirmed is what was sent. */}
      <fieldset className="door-fields" disabled={crossing.isPending}>
        <UnitPicker
          communityId={communityId}
          unit={draft.unit}
          onPick={(unit) => change({ unit, person: null })}
        />
        {draft.unit !== null && names && (
          <PersonChoice
            key={draft.unit.id}
            communityId={communityId}
            unitId={draft.unit.id}
            purpose={kind === "guest" ? "authorise" : "cross"}
            personId={draft.person?.person_id ?? null}
            onPick={(person) => change({ person })}
          />
        )}
        {draft.unit !== null && kind === "guest" && (
          <section className="panel">
            {direction === "in" && (
              <div className="field">
                <label htmlFor={`${id}-name`}>{t.name}</label>
                <input
                  id={`${id}-name`}
                  value={draft.name}
                  maxLength={NAME_MAX_LENGTH}
                  autoComplete="off"
                  aria-invalid={missing === "name"}
                  onChange={(event) => change({ name: event.target.value })}
                />
              </div>
            )}
            <div className="field">
              <label htmlFor={`${id}-document`}>{t.document}</label>
              <input
                id={`${id}-document`}
                value={draft.document}
                autoComplete="off"
                aria-invalid={missing === "document"}
                aria-describedby={`${id}-document-note`}
                onChange={(event) => change({ document: event.target.value })}
              />
              <span id={`${id}-document-note`} className="muted">
                {direction === "in" ? t.documentIn : t.documentOut}
              </span>
            </div>
          </section>
        )}
      </fieldset>
      {missing !== null && (
        <Notice shape="bad" alert>
          {t.missing[missing]}
        </Notice>
      )}
      {crossing.error !== null && (
        <FormFailure failure={failureOf(crossing.error)} rejected={words.rejected} />
      )}
      <div className="door-end">
        <button type="submit" className="btn main door-big" disabled={crossing.isPending}>
          {crossing.isPending ? texts.register.sending : texts.register[direction]}
        </button>
        <button type="button" className="btn" disabled={crossing.isPending} onClick={onCancel}>
          {texts.register.cancel}
        </button>
      </div>
    </form>
  );
}

function FormFailure({ failure, rejected }: { failure: Failure; rejected: string }) {
  switch (failure.kind) {
    case "refused": // without a code the only reason is `not_inside`
      return (
        <Notice shape="bad" alert>
          {t.notInside}
        </Notice>
      );
    case "rejected":
      return (
        <Notice shape="bad" alert>
          {rejected}
        </Notice>
      );
    case "not-found":
      return (
        <Notice shape="bad" alert>
          {t.notFound}
        </Notice>
      );
    // `default` only so the function always returns (consistent-return): nothing about the data.
    case "session":
    case "forbidden":
    case "too-many":
    case "offline":
    case "server":
    default: {
      const [title, text] = commonWords(failure.kind);
      return (
        <Notice shape="warn" alert>
          {texts.refused.unconfirmed}. {title}. {text}{" "}
          {failure.kind === "session" && <Link to="/ingresar">{texts.signIn}</Link>}
        </Notice>
      );
    }
  }
}
