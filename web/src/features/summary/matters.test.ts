import { describe, expect, it } from "vitest";
import { unitBody } from "../../../tests/fixtures";
import { accountMatter, coefficientMatter, onlyStaff, roleMatter } from "./matters";
import { texts } from "./texts";

const units = (...coefficients: string[]) =>
  coefficients.map((coefficient, index) => unitBody("1", index.toString(), coefficient));

describe("coefficientMatter", () => {
  it("is nothing inside the tolerance, its very edge included, on both sides", () => {
    expect(coefficientMatter(units("60.000000", "39.950000"), "0.050")).toBeNull();
    expect(coefficientMatter(units("60.000000", "40.050000"), "0.050")).toBeNull();
  });

  it("says how much is missing or left over outside the tolerance", () => {
    expect(coefficientMatter(units("96.420000"), "0.050")).toEqual({
      kind: "coefficients",
      total: "96.420000",
      gap: "3.580000",
      below: true,
      tolerance: "0.050",
    });
    expect(coefficientMatter(units("100.050001"), "0.050")).toMatchObject({
      gap: "0.050001",
      below: false,
    });
  });

  it("takes only an exact 100 % as solved when the tolerance is unknown", () => {
    expect(coefficientMatter(units("60.000000", "40.000000"), null)).toBeNull();
    expect(coefficientMatter(units("99.999999"), null)).toMatchObject({ tolerance: null });
  });

  it("has nothing to say with no units, and says when a coefficient cannot be read", () => {
    expect(coefficientMatter([], "0.050")).toBeNull();
    expect(coefficientMatter(units("doce"), "0.050")).toEqual({ kind: "unreadable" });
  });
});

describe("accountMatter", () => {
  it("exists only while someone has no account", () => {
    expect(accountMatter(0, 12)).toBeNull();
    expect(accountMatter(3, 12)).toEqual({ kind: "accounts", without: 3, adults: 12 });
  });
});

const ROLES = [{ id: "guard", name: "Portero", permissions: [], system: true }];

function assignment(id: string, valid_until: string | null, person_id = id) {
  return {
    id,
    person_id,
    person_full_name: `Persona ${id}`,
    role_id: "guard",
    granted_by: "a0",
    granted_by_name: null,
    valid_from: "2026-01-01T05:00:00Z",
    valid_until,
  };
}

describe("roleMatter", () => {
  // Late in the evening in Bogotá: already the 23rd in UTC, still the 22nd there.
  const now = new Date("2026-12-23T03:00:00Z");

  it("announces a role whose last day is the seventh from today, and not the eighth", () => {
    // `valid_until` is the next local midnight: the last day is the one before.
    const seventh = assignment("a", "2026-12-30T05:00:00Z");
    const eighth = assignment("b", "2026-12-31T05:00:00Z");
    expect(roleMatter([seventh, eighth], ROLES, now)).toEqual({
      kind: "roles",
      ending: [{ id: "a", person: "Persona a", role: "Portero", lastDay: "2026-12-29" }],
    });
  });

  it("puts the nearest first and leaves out the roles with no end", () => {
    const matter = roleMatter(
      [
        assignment("late", "2026-12-29T05:00:00Z"),
        assignment("open", null),
        assignment("soon", "2026-12-24T05:00:00Z"),
      ],
      ROLES,
      now,
    );
    expect(matter?.kind === "roles" && matter.ending.map((role) => role.id)).toEqual([
      "soon",
      "late",
    ]);
    expect(roleMatter([assignment("open", null)], ROLES, now)).toBeNull();
  });

  it("still announces a role whose name is not in the list, without a name", () => {
    expect(roleMatter([assignment("a", "2026-12-24T05:00:00Z")], [], now)).toMatchObject({
      ending: [{ id: "a", role: "" }],
    });
  });
});

const people = (total: number, unlisted = 0) => ({
  items: [],
  total,
  unlisted_household_members: unlisted,
});

describe("onlyStaff", () => {
  it("counts each person who holds roles once", () => {
    const twoRoles = [assignment("a", null, "p1"), assignment("b", null, "p1")];
    expect(onlyStaff(people(1), twoRoles)).toBe(true);
    expect(onlyStaff(people(2), twoRoles)).toBe(false);
    expect(onlyStaff(people(1, 1), twoRoles)).toBe(false);
    const twoPeople = [assignment("a", null, "p1"), assignment("b", null, "p2")];
    expect(onlyStaff(people(2), twoPeople)).toBe(true);
  });
});

const ending = (count: number) =>
  Array.from({ length: count }, (_, index) => ({
    id: index.toString(),
    person: `Persona ${index.toString()}`,
    role: index === 0 ? "" : "Portero",
    lastDay: "2026-12-27",
  }));

describe("the text of the roles that end", () => {
  it("names three at most, counts the rest and skips a role it cannot name", () => {
    expect(texts.roles.text(ending(2))).toBe(
      "Persona 0, el domingo 27. Persona 1, Portero, el domingo 27.",
    );
    expect(texts.roles.text(ending(5))).toBe(
      "Persona 0, el domingo 27. Persona 1, Portero, el domingo 27. Persona 2, Portero, el domingo 27. Y 2 más.",
    );
  });
});
