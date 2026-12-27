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
    expect(ids({ ...STANDING, permissions: ["gatehouse.operate"] })).toEqual([
      "gate",
      "gate-packages",
      "gate-log",
    ]);
    expect(ids({ ...STANDING, permissions: ["events.convene"] })).toEqual([
      "assemblies",
      "lottery",
    ]);
  });

  it("gives an owner their unit, visitors, packages, the assemblies and the lottery", () => {
    expect(ids({ ...STANDING, relations: [OWNER] })).toEqual([
      "assemblies",
      "lottery",
      "my-unit",
      "visitors",
      "packages",
      "inbox",
    ]);
  });

  it("gives a tenant their unit, visitors and packages, but not the assemblies", () => {
    expect(
      ids({
        ...STANDING,
        relations: [{ unit_id: "u1", tower: "A", number: "101", kind: "tenant" }],
      }),
    ).toEqual(["my-unit", "visitors", "packages", "inbox"]);
  });

  it("gives a household member their unit, packages and inbox, never the visitors", () => {
    expect(
      ids({
        ...STANDING,
        relations: [{ unit_id: "u1", tower: "A", number: "101", kind: "household" }],
      }),
    ).toEqual(["my-unit", "packages", "inbox"]);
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
    const staff = { ...STANDING, permissions: ["reservations.approve" as const] };
    expect(visiblePreview(staff, "reservas")).toBe("reservas");
    expect(visiblePreview(staff, "avisos")).toBeNull();
    expect(visiblePreview(staff, "no-existe")).toBeNull();
  });

  it("gives a resident their own unit's version, and staff the staff screen", () => {
    const owner = { ...STANDING, relations: [OWNER] };
    expect(visiblePreview(owner, "mis-asambleas")).toBe("mis-asambleas");
    expect(visiblePreview(owner, "mi-sorteo")).toBe("mi-sorteo");
    const manager = { ...owner, permissions: ["units.manage" as const] };
    expect(visiblePreview(manager, "estado-de-cuenta")).toBeNull();
    expect(visiblePreview(manager, "mi-unidad")).toBeNull();
  });

  it("never opens a finished section as a preview", () => {
    expect(visiblePreview({ ...STANDING, permissions: ["units.manage"] }, "unidades")).toBeNull();
    expect(
      visiblePreview({ ...STANDING, permissions: ["community.configure"] }, "reglas"),
    ).toBeNull();
    expect(
      visiblePreview({ ...STANDING, permissions: ["gatehouse.operate"] }, "porteria"),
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
    expect(manager.groups.map((entry) => entry.group)).toEqual(["conjunto", "operacion", "unidad"]);
    expect(manager.coming.map((section) => section.id)).toEqual(["assemblies", "lottery", "inbox"]);
    const resident = menuSections({ ...STANDING, relations: [OWNER] });
    expect(resident.groups.map((entry) => entry.group)).toEqual(["unidad"]);
    expect(resident.coming.map((section) => section.id)).toEqual([
      "assemblies",
      "lottery",
      "inbox",
    ]);
    const guard = menuSections({ ...STANDING, permissions: ["gatehouse.operate"] });
    expect(guard.coming).toEqual([]);
    expect(guard.groups.map((entry) => entry.group)).toEqual(["operacion"]);
    // Nothing finished: what is coming stays in its groups, so the menu is not empty.
    const approver = menuSections({ ...STANDING, permissions: ["reservations.approve"] });
    expect(approver.coming).toEqual([]);
    expect(approver.groups.map((entry) => entry.group)).toEqual(["operacion"]);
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
      "visitors",
      "packages",
    ]);
    // A household member authorises nobody.
    expect(barEntries({ ...STANDING, relations: [HOUSEHOLD] })).toEqual([
      "home",
      "my-unit",
      "packages",
    ]);
    expect(barEntries({ ...STANDING, permissions: ["gatehouse.operate"] })).toEqual([
      "home",
      "gate",
      "gate-packages",
      "gate-log",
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
    const guard = { ...STANDING, permissions: ["gatehouse.operate" as const] };
    expect(activeEntry(guard, "porteria")).toBe("gate");
    expect(activeEntry(guard, "porteria/porterias")).toBe("gate");
    expect(activeEntry(guard, "porteria/paquetes")).toBe("gate-packages");
    expect(activeEntry(guard, "porteria/minuta")).toBe("gate-log");
    expect(activeEntry(guard, "porteria-vieja")).toBeUndefined();
    expect(activeEntry(admin, "unidades/u1")).toBe("units");
    const approver = { ...STANDING, permissions: ["reservations.approve" as const] };
    expect(activeEntry(approver, "reservas")).toBe("reservations");
    expect(activeEntry(admin, "reglas")).toBeUndefined(); // not one of theirs
  });
});
