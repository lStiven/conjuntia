import { describe, expect, it } from "vitest";
import { STANDING } from "../../../tests/fixtures";
import { visibleSections } from "./sections";

const ids = (standing: Parameters<typeof visibleSections>[0], dev = true) =>
  visibleSections(standing, dev).map((section) => section.id);
const OWNER = { unit_id: "u1", kind: "owner" } as const;

describe("visible sections", () => {
  it("shows a person with no role and no unit nothing", () => {
    expect(ids(STANDING)).toEqual([]);
  });

  it("follows the permission of each staff section", () => {
    expect(ids({ ...STANDING, permissions: ["units.manage"] })).toEqual(["units", "account"]);
    expect(ids({ ...STANDING, permissions: ["community.configure"] })).toEqual(["rules"]);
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

  it("shows no unfinished section outside development", () => {
    expect(
      ids({ ...STANDING, permissions: ["community.configure"], relations: [OWNER] }, false),
    ).toEqual([]);
  });

  it("shows the finished units section to who manages units, in production too", () => {
    expect(ids({ ...STANDING, permissions: ["units.manage"], relations: [OWNER] }, false)).toEqual([
      "units",
    ]);
  });
});
