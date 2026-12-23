import { useState, type SubmitEvent } from "react";
import type { DocumentType, PersonData } from "../../api/generated/model";
import {
  useChangeLeaseDatesCommunitiesCommunityIdUnitsUnitIdRelationsRelationIdLeaseDatesPost,
  useChangeLeaseEndCommunitiesCommunityIdUnitsUnitIdRelationsRelationIdLeaseEndPost,
  useRegisterHouseholdCommunitiesCommunityIdUnitsUnitIdHouseholdPost,
  useRegisterTenantCommunitiesCommunityIdUnitsUnitIdTenantsPost,
} from "../../api/generated/residents/residents";
import { SidePanel } from "../../components/side-panel/SidePanel";
import { addDays, writtenDay } from "./dates";
import { START_AHEAD_DAYS, leaseDateErrors, type Lease } from "./leases";
import { Choice, Problem } from "./parts";
import {
  EMPTY_PERSON,
  personDataOf,
  personErrors,
  type PersonDraft,
  type PersonError,
} from "./personDraft";
import { texts } from "./texts";
import type { UnitContext } from "./UnitScreen";

const t = texts.form;
const FORM_ID = "people-form";

export type OpenPanel =
  | { readonly kind: "household" }
  | { readonly kind: "tenant" }
  | { readonly kind: "extend"; readonly lease: Lease }
  | { readonly kind: "dates"; readonly lease: Lease };

type FieldError = PersonError | "start" | "end";

interface PanelProps {
  readonly panel: OpenPanel;
  readonly context: UnitContext;
  readonly refresh: () => Promise<unknown>;
  readonly onClose: () => void;
  readonly onDone: (message: string) => void;
}

/** The four forms of "Personas" in one floating card: the house's pattern for a form. */
export function PeoplePanel({ panel, context, refresh, onClose, onDone }: PanelProps) {
  const { communityId, unit, standing, today } = context;
  const ids = { communityId, unitId: unit.id };
  const lease = "lease" in panel ? panel.lease : null;
  const [person, setPerson] = useState<PersonDraft>(EMPTY_PERSON);
  const [start, setStart] = useState(panel.kind === "dates" ? panel.lease.start : today);
  const [end, setEnd] = useState(panel.kind === "dates" ? panel.lease.end : "");
  const [errors, setErrors] = useState<readonly FieldError[]>([]);

  const finish = (message: string) => ({
    onSuccess: async () => {
      onDone(message);
      await refresh();
    },
    // The unit may have changed under the form (or the answer was lost): read it again.
    onError: () => {
      void refresh();
    },
  });
  const household = useRegisterHouseholdCommunitiesCommunityIdUnitsUnitIdHouseholdPost();
  const tenant = useRegisterTenantCommunitiesCommunityIdUnitsUnitIdTenantsPost();
  const extend =
    useChangeLeaseEndCommunitiesCommunityIdUnitsUnitIdRelationsRelationIdLeaseEndPost();
  const move =
    useChangeLeaseDatesCommunitiesCommunityIdUnitsUnitIdRelationsRelationIdLeaseDatesPost();
  const running = { household, tenant, extend, dates: move }[panel.kind];

  function find(): FieldError[] {
    switch (panel.kind) {
      case "household":
        return personErrors(person);
      case "tenant":
        return [...personErrors(person), ...leaseDateErrors(start, end, today)];
      case "extend":
        return end > panel.lease.end ? [] : ["end"];
      case "dates":
      default:
        return leaseDateErrors(start, end, today);
    }
  }

  function send(data: PersonData) {
    switch (panel.kind) {
      case "household":
        // Always under oneself: whoever also administers units must name the sponsor.
        household.mutate(
          { ...ids, data: { person: data, sponsor_person_id: standing.person_id } },
          finish(t.household.done(data.full_name, person.minor)),
        );
        return;
      case "tenant":
        tenant.mutate(
          { ...ids, data: { person: data, start, end } },
          finish(t.tenant.done(data.full_name)),
        );
        return;
      case "extend":
        extend.mutate(
          { ...ids, relationId: panel.lease.id, data: { end } },
          finish(t.extend.done(writtenDay(end))),
        );
        return;
      case "dates":
        move.mutate(
          { ...ids, relationId: panel.lease.id, data: { start, end } },
          finish(t.dates.done),
        );
    }
  }

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (running.isPending) {
      return;
    }
    const found = find();
    setErrors(found);
    if (found.length === 0) {
      send(personDataOf(person));
    }
  }

  const words = t[panel.kind];
  const lead =
    typeof words.lead === "string" ? words.lead : words.lead(writtenDay(lease?.end ?? today));
  const rule =
    typeof words.rule === "string"
      ? words.rule
      : words.rule[unit.kind === "tenant" ? "tenant" : "owner"];
  const withPerson = panel.kind === "household" || panel.kind === "tenant";
  const withStart = panel.kind === "tenant" || panel.kind === "dates";

  return (
    <SidePanel
      title={words.title}
      closeLabel={t.close}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t.cancel}
          </button>
          <button type="submit" form={FORM_ID} className="btn main" disabled={running.isPending}>
            {running.isPending ? t.saving : words.submit}
          </button>
        </>
      }
    >
      <form id={FORM_ID} className="mu-form" onSubmit={submit} noValidate>
        <p className="muted">{lead}</p>
        {withPerson && (
          <PersonFields
            value={person}
            onChange={setPerson}
            mayBeMinor={panel.kind === "household"}
            errors={errors}
            busy={running.isPending}
          />
        )}
        {withStart && (
          <DateField
            label={t.start}
            hint={t.startHint}
            error={errors.includes("start") ? t.errors.start : null}
            value={start}
            min={today}
            max={addDays(today, START_AHEAD_DAYS)}
            busy={running.isPending}
            onChange={setStart}
          />
        )}
        {panel.kind !== "household" && (
          <DateField
            label={panel.kind === "extend" ? t.newEnd : t.end}
            hint={t.endHint}
            error={
              !errors.includes("end")
                ? null
                : panel.kind === "extend"
                  ? t.errors.extension(writtenDay(panel.lease.end))
                  : t.errors.end
            }
            value={end}
            min={panel.kind === "extend" ? addDays(panel.lease.end, 1) : start}
            busy={running.isPending}
            onChange={setEnd}
          />
        )}
        <p className="muted">{rule}</p>
        {running.isError && (
          <Problem error={running.error} action={withPerson ? "register" : "lease"} />
        )}
      </form>
    </SidePanel>
  );
}

function TextField({
  label,
  hint,
  error,
  value,
  maxLength,
  type = "text",
  busy,
  onChange,
}: {
  label: string;
  hint?: string;
  error: string | null;
  value: string;
  maxLength: number;
  type?: "text" | "email";
  busy: boolean;
  onChange: (value: string) => void;
}) {
  return (
    <div>
      <label className="field">
        {label}
        <input
          type={type}
          value={value}
          maxLength={maxLength}
          autoComplete="off"
          readOnly={busy}
          aria-invalid={error !== null}
          onChange={(event) => {
            onChange(event.target.value);
          }}
        />
        {hint !== undefined && <span className="muted">{hint}</span>}
      </label>
      <FieldProblem message={error} />
    </div>
  );
}

function DateField({
  label,
  hint,
  error,
  value,
  min,
  max,
  busy,
  onChange,
}: {
  label: string;
  hint: string;
  error: string | null;
  value: string;
  min: string;
  max?: string;
  busy: boolean;
  onChange: (value: string) => void;
}) {
  return (
    <div>
      <label className="field">
        {label}
        <input
          type="date"
          value={value}
          min={min}
          max={max}
          readOnly={busy}
          aria-invalid={error !== null}
          onChange={(event) => {
            onChange(event.target.value);
          }}
        />
        <span className="muted">{hint}</span>
      </label>
      <FieldProblem message={error} />
    </div>
  );
}

function FieldProblem({ message }: { message: string | null }) {
  return (
    message !== null && (
      <p className="mu-error" role="alert">
        {message}
      </p>
    )
  );
}

const DOCUMENT_TYPES: readonly DocumentType[] = ["CC", "CE", "TI", "PA", "PPT"];

function PersonFields({
  value,
  onChange,
  mayBeMinor,
  errors,
  busy,
}: {
  value: PersonDraft;
  onChange: (value: PersonDraft) => void;
  mayBeMinor: boolean;
  errors: readonly FieldError[];
  busy: boolean;
}) {
  const problem = (field: PersonError) => (errors.includes(field) ? t.errors[field] : null);
  return (
    <>
      {mayBeMinor && (
        <Choice
          legend={t.age}
          name="age"
          options={[
            { value: "adult", label: t.adult },
            { value: "minor", label: t.minor },
          ]}
          value={value.minor ? "minor" : "adult"}
          disabled={busy}
          onChange={(age) => {
            onChange({ ...value, minor: age === "minor" });
          }}
        />
      )}
      <TextField
        label={t.fullName}
        error={problem("name")}
        value={value.fullName}
        maxLength={200}
        busy={busy}
        onChange={(fullName) => {
          onChange({ ...value, fullName });
        }}
      />
      {value.minor ? (
        <p className="muted">{t.minorHint}</p>
      ) : (
        <>
          <label className="field">
            {t.documentType}
            <select
              value={value.documentType}
              disabled={busy}
              onChange={(event) => {
                const documentType = DOCUMENT_TYPES.find((type) => type === event.target.value);
                if (documentType !== undefined) {
                  onChange({ ...value, documentType });
                }
              }}
            >
              {DOCUMENT_TYPES.map((type) => (
                <option key={type} value={type}>
                  {t.documentTypes[type]}
                </option>
              ))}
            </select>
          </label>
          <TextField
            label={t.documentNumber}
            hint={t.documentHint}
            error={problem("document")}
            value={value.documentNumber}
            maxLength={30}
            busy={busy}
            onChange={(documentNumber) => {
              onChange({ ...value, documentNumber });
            }}
          />
          <TextField
            label={t.email}
            hint={t.emailHint}
            error={problem("email")}
            type="email"
            value={value.email}
            maxLength={254}
            busy={busy}
            onChange={(email) => {
              onChange({ ...value, email });
            }}
          />
        </>
      )}
    </>
  );
}
