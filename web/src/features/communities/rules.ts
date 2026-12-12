import { RuleName } from "../../api/generated/model";
import type {
  LotteryFrequency,
  RulesChangeRequest,
  RulesResponse,
} from "../../api/generated/model";
import { withComma } from "./coefficient";
import { texts } from "./texts";

/** The rules whose value is a whole number. */
export type IntRule =
  | "max_proxies_per_person"
  | "min_notice_days"
  | "temporary_pass_days"
  | "max_people_per_tenant"
  | "max_tenants_per_unit"
  | "max_active_visitor_qr_per_unit"
  | "max_active_passes_per_unit"
  | "outstanding_items_deadline_days"
  | "assembly_entry_limit_minutes";

/** The rules that are a yes or a no. */
export type BoolRule = "unit_with_outstanding_items_may_vote" | "tenant_may_enter_lottery";

/**
 * How a rule is typed and drawn. The ranges are the backend's (`communities/CLAUDE.md`,
 * "Configurable rules"): the screen repeats them only to stop the stepper at its ends and to warn
 * before sending; the backend's answer is still the truth.
 */
export type RuleField =
  | { readonly kind: "int"; readonly rule: IntRule; readonly min: number; readonly max: number }
  | { readonly kind: "bool"; readonly rule: BoolRule }
  | { readonly kind: "frequency"; readonly rule: "lottery_frequency" }
  | { readonly kind: "decimal"; readonly rule: "coefficient_tolerance" };

export type RuleGroupId = "assemblies" | "lottery" | "residents" | "gate" | "coefficients";

/** The groups of the approved mockup (screen 1.5), in its order. */
export const RULE_GROUPS: readonly {
  readonly id: RuleGroupId;
  readonly fields: readonly RuleField[];
}[] = [
  {
    id: "assemblies",
    fields: [
      { kind: "int", rule: "min_notice_days", min: 15, max: 60 },
      { kind: "int", rule: "max_proxies_per_person", min: 0, max: 5 },
      { kind: "bool", rule: "unit_with_outstanding_items_may_vote" },
      { kind: "int", rule: "outstanding_items_deadline_days", min: 1, max: 30 },
      { kind: "int", rule: "assembly_entry_limit_minutes", min: 0, max: 1440 },
    ],
  },
  {
    id: "lottery",
    fields: [
      { kind: "bool", rule: "tenant_may_enter_lottery" },
      { kind: "frequency", rule: "lottery_frequency" },
    ],
  },
  {
    id: "residents",
    fields: [
      { kind: "int", rule: "max_tenants_per_unit", min: 1, max: 6 },
      { kind: "int", rule: "max_people_per_tenant", min: 0, max: 4 },
    ],
  },
  {
    id: "gate",
    fields: [
      { kind: "int", rule: "max_active_visitor_qr_per_unit", min: 1, max: 50 },
      { kind: "int", rule: "max_active_passes_per_unit", min: 1, max: 10 },
      { kind: "int", rule: "temporary_pass_days", min: 1, max: 2 },
    ],
  },
  { id: "coefficients", fields: [{ kind: "decimal", rule: "coefficient_tolerance" }] },
];

export const RULE_FIELDS: readonly RuleField[] = RULE_GROUPS.flatMap((group) => group.fields);

/**
 * The two independent columns of the rules grid (approved mockup MC · 5, screen 1.5): Asambleas
 * and Sorteos on the left, Residentes, Portería and Coeficientes on the right. On a narrow screen
 * the left column comes first, then the right.
 */
export const RULE_COLUMNS: readonly (typeof RULE_GROUPS)[] = [
  ["assemblies", "lottery"],
  ["residents", "gate", "coefficients"],
].map((ids) => RULE_GROUPS.filter((group) => ids.includes(group.id)));

type IntField = Extract<RuleField, { kind: "int" }>;

/** The range a whole-number rule accepts, said once from the same numbers that stop the stepper. */
export function rangeOf(field: IntField): string {
  return field.max - field.min === 1
    ? `${String(field.min)} o ${String(field.max)}.`
    : `Entre ${String(field.min)} y ${String(field.max)}.`;
}

/** What a rule's field says under its name: its range (whole numbers) and what it is for. */
export function hintOf(field: RuleField): string {
  const note = texts.rules.fields[field.rule].hint;
  return field.kind === "int" ? `${rangeOf(field)} ${note}` : note;
}

export const FREQUENCIES: readonly LotteryFrequency[] = ["quarterly", "semiannual", "yearly"];

/** What the person typed or picked, per rule; a rule they did not touch is absent. */
export type Drafts = Partial<Record<RuleName, string>>;

/** A rule's saved value as the form shows it: text for numbers, "true"/"false", the frequency. */
export function shownValue(field: RuleField, rules: RulesResponse): string {
  if (field.kind === "frequency") {
    return rules.lottery_frequency;
  }
  if (field.kind === "decimal") {
    return withComma(rules.coefficient_tolerance);
  }
  return String(rules[field.rule]);
}

const WHOLE = /^\d{1,5}$/;
const DECIMAL = /^\d+(?:[.,]\d+)?$/;

/** A plain decimal written one way: dot separator, no leading or trailing zeros. */
function normalDecimal(value: string): string {
  const [whole = "", fraction = ""] = value.replace(",", ".").split(".");
  return `${whole.replace(/^0+(?=\d)/, "")}.${fraction.replace(/0+$/, "")}`;
}

/** The same plain decimal, whatever the separator and the zeros: "0,05" and "0.050". */
function sameDecimal(a: string, b: string): boolean {
  return normalDecimal(a) === normalDecimal(b);
}

/** Whether the draft says something other than the saved value. */
export function isChanged(field: RuleField, draft: string, rules: RulesResponse): boolean {
  const saved = shownValue(field, rules);
  if (field.kind === "decimal" && DECIMAL.test(draft.trim())) {
    return !sameDecimal(draft.trim(), saved);
  }
  // "015" is the saved 15: a whole number is compared as a number, never as text.
  if (field.kind === "int" && WHOLE.test(draft.trim())) {
    return Number(draft.trim()) !== Number(saved);
  }
  return draft.trim() !== saved;
}

/** Whether the draft can be sent at all: the range is the backend's to judge. */
export function isWellFormed(field: RuleField, draft: string): boolean {
  if (field.kind === "int") {
    return WHOLE.test(draft.trim());
  }
  if (field.kind === "decimal") {
    return DECIMAL.test(draft.trim());
  }
  if (field.kind === "bool") {
    return draft === "true" || draft === "false";
  }
  return FREQUENCIES.some((frequency) => frequency === draft);
}

/** A well-formed whole number outside the rule's range; the decimal is left to the backend. */
export function isOutOfRange(field: RuleField, draft: string): boolean {
  if (field.kind !== "int" || !WHOLE.test(draft.trim())) {
    return false;
  }
  const value = Number(draft.trim());
  return value < field.min || value > field.max;
}

/** The changed rules, in the screen's order. */
export function changedFields(drafts: Drafts, rules: RulesResponse): RuleField[] {
  return RULE_FIELDS.filter((field) => {
    const draft = drafts[field.rule];
    return draft !== undefined && isChanged(field, draft, rules);
  });
}

/** The body of `PATCH /rules`: only the rules that change, each in its JSON type. */
export function changeRequest(fields: readonly RuleField[], drafts: Drafts): RulesChangeRequest {
  const body: RulesChangeRequest = {};
  for (const field of fields) {
    const draft = (drafts[field.rule] ?? "").trim();
    switch (field.kind) {
      case "int":
        body[field.rule] = Number(draft);
        break;
      case "bool":
        body[field.rule] = draft === "true";
        break;
      case "frequency": {
        const frequency = FREQUENCIES.find((value) => value === draft);
        if (frequency !== undefined) {
          body.lottery_frequency = frequency;
        }
        break;
      }
      case "decimal":
        // A coefficient travels as a string with a dot, never as a JSON number.
        body.coefficient_tolerance = draft.replace(",", ".");
        break;
    }
  }
  return body;
}

function isRuleName(value: unknown): value is RuleName {
  return Object.values(RuleName).some((name) => name === value);
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

/**
 * The rules a 422 refused. FastAPI's issues name the field in `loc`; a domain refusal starts
 * with the rule's API key ("max_proxies_per_person must be between 0 and 5"). Only the key is
 * read, never the English text, which the screen does not show.
 */
export function refusedRules(body: unknown): RuleName[] {
  const detail = isObject(body) ? body["detail"] : undefined;
  if (typeof detail === "string") {
    const first = detail.split(" ")[0];
    return isRuleName(first) ? [first] : [];
  }
  if (!Array.isArray(detail)) {
    return [];
  }
  const names = detail.flatMap((issue: unknown) => {
    const loc = isObject(issue) ? issue["loc"] : undefined;
    return Array.isArray(loc) ? loc.filter(isRuleName) : [];
  });
  return [...new Set(names)];
}
