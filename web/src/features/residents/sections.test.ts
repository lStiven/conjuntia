import { describe, expect, it } from "vitest";
import { STANDING } from "../../../tests/fixtures";
import { COMMUNITY_PREVIEWS, type CommunityPreviewSlug } from "../preview";
import {
  SECTIONS,
  activeEntry,
  barEntries,
  menuSections,
  sectionGroups,
  visiblePreview,
  visibleSections,
} from "./sections";

const ids = (standing: Parameters<typeof visibleSections>[0]) =>
  visibleSections(standing).map((section) => section.id);
const OWNER = { unit_id: "u1", tower: "A", number: "101", kind: "owner" } as const;

describe("visible sections", () => {
  it("shows a person with no role and no unit nothing", () => {
    expect(ids(STANDING)).toEqual([]);
  });

  it("follows the permission of each staff section", () => {
    expect(ids({ ...STANDING, permissions: ["units.manage"] })).toEqual([
      "units",
      "people",
      "account",
    ]);
    expect(ids({ ...STANDING, permissions: ["community.configure"] })).toEqual([
      "roles",
      "rules",
      "notices",
    ]);
    expect(ids({ ...STANDING, permissions: ["reservations.approve"] })).toEqual(["reservations"]);
    expect(ids({ ...STANDING, permissions: ["service_requests.handle"] })).toEqual(["requests"]);
    expect(ids({ ...STANDING, permissions: ["gatehouse.operate"] })).toEqual(["gate"]);
    expect(ids({ ...STANDING, permissions: ["events.convene"] })).toEqual([
      "assemblies",
      "lottery",
    ]);
  });

  it("gives an owner their unit, the account status, the assemblies and the lottery", () => {
    expect(ids({ ...STANDING, relations: [OWNER] })).toEqual([
      "my-account",
      "assemblies",
      "lottery",
      "my-unit",
      "inbox",
    ]);
  });

  it("gives a tenant their unit and its account status, but not the assemblies", () => {
    expect(
      ids({
        ...STANDING,
        relations: [{ unit_id: "u1", tower: "A", number: "101", kind: "tenant" }],
      }),
    ).toEqual(["my-account", "my-unit", "inbox"]);
  });

  it("gives a household member only their unit and the inbox", () => {
    expect(
      ids({
        ...STANDING,
        relations: [{ unit_id: "u1", tower: "A", number: "101", kind: "household" }],
      }),
    ).toEqual(["my-unit", "inbox"]);
  });

  it("shows the unconnected sections too, as previews, in production as well", () => {
    expect(
      visibleSections({ ...STANDING, permissions: ["units.manage", "community.configure"] }).map(
        (section) => [section.id, section.ready],
      ),
    ).toEqual([
      ["units", true],
      ["people", true],
      ["roles", true],
      ["rules", true],
      ["account", true],
      ["notices", false],
    ]);
  });

  it("gives every unconnected section a preview of its own", () => {
    const previews: CommunityPreviewSlug[] = [];
    for (const section of SECTIONS) {
      if (!section.ready) {
        previews.push(section.preview);
        if (section.residentPreview !== undefined) {
          previews.push(section.residentPreview.slug);
        }
      }
    }
    expect(new Set(previews).size).toBe(previews.length);
    for (const slug of previews) {
      expect(COMMUNITY_PREVIEWS[slug].cards.length).toBeGreaterThan(0);
    }
  });
});

describe("visible preview", () => {
  it("opens only a preview of a section the person sees", () => {
    const gate = { ...STANDING, permissions: ["gatehouse.operate" as const] };
    expect(visiblePreview(gate, "porteria")).toBe("porteria");
    expect(visiblePreview(gate, "avisos")).toBeNull();
    expect(visiblePreview(gate, "no-existe")).toBeNull();
  });

  it("gives a resident their own unit's version, and staff the staff screen", () => {
    const owner = { ...STANDING, relations: [OWNER] };
    expect(visiblePreview(owner, "mi-estado-de-cuenta")).toBe("mi-estado-de-cuenta");
    expect(visiblePreview(owner, "mis-asambleas")).toBe("mis-asambleas");
    expect(visiblePreview(owner, "mi-sorteo")).toBe("mi-sorteo");
    const manager = { ...owner, permissions: ["units.manage" as const] };
    expect(visiblePreview(manager, "estado-de-cuenta")).toBeNull();
    expect(visiblePreview(manager, "mi-estado-de-cuenta")).toBeNull();
  });

  it("never opens a finished section as a preview", () => {
    expect(visiblePreview({ ...STANDING, permissions: ["units.manage"] }, "unidades")).toBeNull();
    expect(
      visiblePreview({ ...STANDING, permissions: ["community.configure"] }, "reglas"),
    ).toBeNull();
  });
});

describe("section groups", () => {
  it("lays the sections out by the mockup's groups, leaving empty ones out", () => {
    const groups = sectionGroups(
      visibleSections({
        ...STANDING,
        permissions: ["units.manage", "gatehouse.operate", "events.convene", "community.configure"],
      }),
    );
    expect(groups.map((entry) => entry.group)).toEqual([
      "conjunto",
      "operacion",
      "decisiones",
      "comunicacion",
    ]);
    expect(groups[0]?.items.map((section) => section.id)).toEqual([
      "units",
      "people",
      "roles",
      "rules",
      "account",
    ]);
  });

  it("is empty when there is nothing to show", () => {
    expect(sectionGroups([])).toEqual([]);
  });

  it("sets apart what is coming, only for whoever has a finished screen", () => {
    const manager = menuSections({
      ...STANDING,
      permissions: ["units.manage", "gatehouse.operate"],
      relations: [OWNER],
    });
    expect(manager.groups.map((entry) => entry.group)).toEqual(["conjunto"]);
    expect(manager.coming.map((section) => section.id)).toEqual([
      "gate",
      "assemblies",
      "lottery",
      "my-unit",
      "inbox",
    ]);
    const resident = menuSections({ ...STANDING, relations: [OWNER] });
    expect(resident.coming).toEqual([]);
    expect(resident.groups.map((entry) => entry.group)).toEqual([
      "conjunto",
      "decisiones",
      "unidad",
    ]);
  });
});

describe("the phone's bottom bar (design roadmap 2.1)", () => {
  const HOUSEHOLD = { ...OWNER, kind: "household" } as const;

  it("gives each role the start and the screens it uses most, at most four in all", () => {
    const everything = {
      ...STANDING,
      permissions: ["community.configure", "units.manage", "gatehouse.operate"] as const,
      relations: [OWNER],
    };
    expect(barEntries({ ...everything, permissions: [...everything.permissions] })).toEqual([
      "home",
      "units",
      "people",
      "account",
    ]);
    expect(barEntries({ ...STANDING, relations: [OWNER] })).toEqual([
      "home",
      "my-unit",
      "inbox",
      "my-account",
    ]);
    // A household member has no account status of their own.
    expect(barEntries({ ...STANDING, relations: [HOUSEHOLD] })).toEqual([
      "home",
      "my-unit",
      "inbox",
    ]);
    expect(barEntries({ ...STANDING, permissions: ["gatehouse.operate"] })).toEqual([
      "home",
      "gate",
    ]);
    // Configuration alone (Roles, Reglas) is never in the bar: it waits in "Más".
    expect(barEntries({ ...STANDING, permissions: ["community.configure"] })).toEqual(["home"]);
  });

  it("knows the open screen's entry, its sub-pages and previews included", () => {
    const admin = { ...STANDING, permissions: ["units.manage" as const] };
    expect(activeEntry(admin, "")).toBe("home");
    expect(activeEntry(admin, "unidades")).toBe("units");
    expect(activeEntry(admin, "estado-de-cuenta")).toBe("account");
    expect(activeEntry({ ...STANDING, relations: [OWNER] }, "mi-unidad")).toBe("my-unit");
    expect(activeEntry(admin, "reglas")).toBeUndefined(); // not one of theirs
  });
});
