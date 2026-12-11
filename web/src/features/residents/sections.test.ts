import { describe, expect, it } from "vitest";
import { STANDING } from "../../../tests/fixtures";
import { SECTIONS, sectionGroups, visibleSections } from "./sections";

const ids = (standing: Parameters<typeof visibleSections>[0]) =>
  visibleSections(standing).map((section) => section.id);
const OWNER = { unit_id: "u1", kind: "owner" } as const;

describe("visible sections", () => {
  it("shows a person with no role and no unit nothing", () => {
    expect(ids(STANDING)).toEqual([]);
  });

  it("follows the permission of each staff section", () => {
    expect(ids({ ...STANDING, permissions: ["units.manage"] })).toEqual(["units", "account"]);
    expect(ids({ ...STANDING, permissions: ["community.configure"] })).toEqual(["roles", "rules"]);
    expect(ids({ ...STANDING, permissions: ["reservations.approve"] })).toEqual(["reservations"]);
    expect(ids({ ...STANDING, permissions: ["service_requests.handle"] })).toEqual(["requests"]);
    expect(ids({ ...STANDING, permissions: ["gatehouse.operate"] })).toEqual(["gate"]);
    expect(ids({ ...STANDING, permissions: ["events.convene"] })).toEqual(["assemblies"]);
  });

  it("gives an owner their unit, the account status and the assemblies", () => {
    expect(ids({ ...STANDING, relations: [OWNER] })).toEqual(["account", "assemblies", "my-unit"]);
  });

  it("gives a tenant their unit and its account status, but not the assemblies", () => {
    expect(ids({ ...STANDING, relations: [{ unit_id: "u1", kind: "tenant" }] })).toEqual([
      "account",
      "my-unit",
    ]);
  });

  it("gives a household member only their unit", () => {
    expect(ids({ ...STANDING, relations: [{ unit_id: "u1", kind: "household" }] })).toEqual([
      "my-unit",
    ]);
  });

  it("shows the unfinished sections too, as coming, in production as well", () => {
    expect(
      visibleSections({ ...STANDING, permissions: ["units.manage", "community.configure"] }).map(
        (section) => [section.id, section.ready],
      ),
    ).toEqual([
      ["units", true],
      ["roles", false],
      ["rules", false],
      ["account", false],
    ]);
  });

  it("opens a link only for a finished section", () => {
    // A finished section without a route would render as plain text in the menu.
    expect(SECTIONS.filter((section) => section.ready && section.to === undefined)).toEqual([]);
  });
});

describe("section groups", () => {
  it("lays the sections out by the mockup's groups, leaving empty ones out", () => {
    const standing = {
      ...STANDING,
      permissions: ["units.manage", "gatehouse.operate", "events.convene"] as const,
    };
    const groups = sectionGroups(
      visibleSections({ ...standing, permissions: [...standing.permissions] }),
    );
    expect(groups.map((entry) => entry.group)).toEqual(["conjunto", "operacion", "decisiones"]);
    expect(groups[0]?.items.map((section) => section.id)).toEqual(["units", "account"]);
  });

  it("is empty when there is nothing to show", () => {
    expect(sectionGroups([])).toEqual([]);
  });
});
