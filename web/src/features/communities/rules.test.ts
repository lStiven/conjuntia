import { describe, expect, it } from "vitest";
import { RuleName, type RulesResponse } from "../../api/generated/model";
import { RULES } from "../../../tests/fixtures";
import {
  RULE_COLUMNS,
  RULE_FIELDS,
  RULE_GROUPS,
  changeRequest,
  changedFields,
  hintOf,
  isChanged,
  isWellFormed,
  refusedRules,
  type RuleField,
} from "./rules";

const SAVED: RulesResponse = RULES;
const field = (rule: RuleName): RuleField => {
  const found = RULE_FIELDS.find((entry) => entry.rule === rule);
  if (found === undefined) {
    throw new Error(`no field for ${rule}`);
  }
  return found;
};

describe("rule fields", () => {
  it("draws every rule the backend has, once", () => {
    expect(RULE_FIELDS.map((entry) => entry.rule).toSorted()).toEqual(
      Object.values(RuleName).toSorted(),
    );
  });
});

describe("ranges and columns", () => {
  it("says each whole number's range from the numbers that stop its stepper", () => {
    expect(hintOf(field("min_notice_days"))).toBe("Entre 15 y 60. Antes de cada asamblea.");
    expect(hintOf(field("temporary_pass_days"))).toBe("1 o 2. Días que dura el pase.");
    // Every whole-number rule opens its hint with its own range, so the text cannot drift from it.
    const drifted = RULE_FIELDS.filter(
      (entry) =>
        entry.kind === "int" &&
        !hintOf(entry).startsWith(
          entry.max - entry.min === 1
            ? `${String(entry.min)} o ${String(entry.max)}. `
            : `Entre ${String(entry.min)} y ${String(entry.max)}. `,
        ),
    );
    expect(drifted).toEqual([]);
  });

  it("leaves the hint of the other rules as written", () => {
    expect(hintOf(field("lottery_frequency"))).toBe("Cada cuánto se sortea.");
  });

  it("puts every group in exactly one of the two columns", () => {
    expect(RULE_COLUMNS.map((column) => column.map((group) => group.id))).toEqual([
      ["assemblies", "lottery"],
      ["residents", "gate", "coefficients"],
    ]);
    expect(RULE_COLUMNS.flat()).toHaveLength(RULE_GROUPS.length);
  });
});

describe("what changed", () => {
  it("ignores a rule typed back to its saved value, and the tolerance written another way", () => {
    expect(isChanged(field("max_proxies_per_person"), " 2 ", SAVED)).toBe(false);
    expect(isChanged(field("coefficient_tolerance"), "0,05", SAVED)).toBe(false);
    expect(isChanged(field("coefficient_tolerance"), "0.0500", SAVED)).toBe(false);
    expect(isChanged(field("coefficient_tolerance"), "0,1", SAVED)).toBe(true);
    expect(isChanged(field("lottery_frequency"), "yearly", SAVED)).toBe(false);
  });

  it("lists only the changed rules, in the screen's order", () => {
    const drafts = {
      max_proxies_per_person: "3",
      min_notice_days: "15",
      lottery_frequency: "quarterly",
    };
    expect(changedFields(drafts, SAVED).map((entry) => entry.rule)).toEqual([
      "max_proxies_per_person",
      "lottery_frequency",
    ]);
  });
});

describe("well formed", () => {
  it("takes whole numbers and plain decimals; the range is the backend's", () => {
    expect(isWellFormed(field("min_notice_days"), "99")).toBe(true);
    expect(isWellFormed(field("min_notice_days"), "2,5")).toBe(false);
    expect(isWellFormed(field("min_notice_days"), "")).toBe(false);
    expect(isWellFormed(field("coefficient_tolerance"), "0,125")).toBe(true);
    expect(isWellFormed(field("coefficient_tolerance"), "abc")).toBe(false);
    expect(isWellFormed(field("tenant_may_enter_lottery"), "true")).toBe(true);
    expect(isWellFormed(field("tenant_may_enter_lottery"), "sí")).toBe(false);
    expect(isWellFormed(field("lottery_frequency"), "monthly")).toBe(false);
  });
});

describe("the request", () => {
  it("sends each rule in its JSON type, and the tolerance as a string with a dot", () => {
    const fields = [
      field("max_proxies_per_person"),
      field("tenant_may_enter_lottery"),
      field("lottery_frequency"),
      field("coefficient_tolerance"),
    ];
    expect(
      changeRequest(fields, {
        max_proxies_per_person: "3",
        tenant_may_enter_lottery: "true",
        lottery_frequency: "semiannual",
        coefficient_tolerance: "0,1",
      }),
    ).toEqual({
      max_proxies_per_person: 3,
      tenant_may_enter_lottery: true,
      lottery_frequency: "semiannual",
      coefficient_tolerance: "0.1",
    });
  });

  it("leaves out a frequency it does not know", () => {
    expect(changeRequest([field("lottery_frequency")], { lottery_frequency: "monthly" })).toEqual(
      {},
    );
  });
});

describe("refused rules", () => {
  it("reads the rule from a domain refusal's first word, never the rest of the text", () => {
    expect(refusedRules({ detail: "max_proxies_per_person must be between 0 and 5" })).toEqual([
      "max_proxies_per_person",
    ]);
    expect(refusedRules({ detail: "Something else went wrong" })).toEqual([]);
  });

  it("reads the rules FastAPI names in each issue's location", () => {
    expect(
      refusedRules({
        detail: [
          { loc: ["body", "min_notice_days"], msg: "x", type: "int_type" },
          { loc: ["body", "min_notice_days"], msg: "y", type: "int_type" },
          { loc: ["body"], msg: "z", type: "missing" },
        ],
      }),
    ).toEqual(["min_notice_days"]);
    expect(refusedRules(null)).toEqual([]);
    expect(refusedRules({ detail: 3 })).toEqual([]);
  });
});
