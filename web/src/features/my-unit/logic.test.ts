import { describe, expect, it } from "vitest";
import { ApiError, NetworkError } from "../../api/client";
import { STANDING } from "../../../tests/fixtures";
import { CHILD, ME_OWNER, TENANT, movement, qrCode, tempPass } from "../../../tests/unit";
import { addDays, dayHeading, daysBetween, momentOf, shortWeekday, writtenDay } from "./dates";
import { leaseDateErrors, leasesOf, mayDo } from "./leases";
import { byDay, describeMovement } from "./movements";
import { EMPTY_PERSON, personDataOf, personErrors } from "./personDraft";
import { describeProblem, sessionEnded } from "./problem";
import { texts } from "./texts";
import { isTitular, myUnits } from "./units";
import { visitOfPass, visitOfQr, visitsOf } from "./visits";

const TODAY = "2026-12-13";
const NOW = new Date("2026-12-13T20:00:00Z");

const at = (unit_id: string, kind: "owner" | "tenant" | "household") =>
  ({ unit_id, tower: "2", number: unit_id, kind }) as const;

const state = (over: Parameters<typeof qrCode>[0]) =>
  visitOfQr(qrCode({ valid_on: TODAY, ...over }), NOW).state;

const lease = (start: string, end: string, not_renewing = false) =>
  leasesOf(
    [
      {
        ...TENANT,
        valid_from: `${start}T05:00:00Z`,
        valid_until: `${end}T05:00:00Z`,
        not_renewing,
      },
      ME_OWNER,
    ],
    TODAY,
  )[0];

const refusal = (status: number) => new ApiError(status, { detail: "x" }, new Headers());

describe("the person's units", () => {
  it("lists each unit once, by the strongest relation, those they answer for first", () => {
    const units = myUnits({
      ...STANDING,
      relations: [at("b", "household"), at("a", "household"), at("a", "owner"), at("c", "tenant")],
    });
    expect(units.map((unit) => [unit.id, unit.kind])).toEqual([
      ["a", "owner"],
      ["c", "tenant"],
      ["b", "household"],
    ]);
    expect(units.map(isTitular)).toEqual([true, true, false]);
  });
});

describe("days", () => {
  it("adds and counts calendar days across a month and a year", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2027-03-01", -1)).toBe("2027-02-28");
    expect(daysBetween("2026-12-13", "2027-01-13")).toBe(31);
    expect(writtenDay("2027-06-30")).toBe("30 de junio de 2027");
    expect(shortWeekday(TODAY)).toBe("dom");
  });

  it("says a moment as people do, by the day it was in Bogotá", () => {
    expect(momentOf("2026-12-13T23:15:00Z", TODAY)).toMatch(/^hoy a las 6:15\sp\.\sm\.$/);
    // 03:00 UTC of the 13th is still the 12th in Bogotá.
    expect(momentOf("2026-12-13T03:00:00Z", TODAY)).toMatch(/^ayer a las 10:00\sp\.\sm\.$/);
    expect(momentOf("2026-12-06T16:05:00Z", TODAY)).toMatch(
      /^el 6 de diciembre a las 11:05\sa\.\sm\.$/,
    );
    expect(dayHeading(TODAY, TODAY)).toBe("Hoy");
    expect(dayHeading("2026-12-12", TODAY)).toBe("Ayer");
    expect(dayHeading("2026-12-11", TODAY)).toBe("viernes, 11 de diciembre");
  });
});

describe("codes and passes", () => {
  it("tells a code's state from its entry, its void and its day", () => {
    expect(state({})).toBe("active");
    expect(state({ valid_on: "2026-12-14" })).toBe("active");
    expect(state({ valid_on: "2026-12-12" })).toBe("expired");
    expect(state({ status: "void" })).toBe("void");
    expect(state({ entered_at: "2026-12-13T19:47:00Z" })).toBe("used");
  });

  it("says when each one serves or served", () => {
    const today = visitOfQr(qrCode({ valid_on: TODAY }), NOW);
    expect(today.detail).toBe("Código de un día, hoy");
    expect(today.terms).toBe("Una sola entrada, hoy");
    expect(visitOfQr(qrCode({ valid_on: "2026-12-14" }), NOW).terms).toBe(
      "Una sola entrada, lunes, 14 de diciembre",
    );
    expect(visitOfQr(qrCode({ valid_on: "2026-12-05" }), NOW).detail).toBe(
      "Era para el 5 de diciembre",
    );
    expect(
      visitOfQr(qrCode({ valid_on: TODAY, entered_at: "2026-12-13T19:47:00Z" }), NOW).detail,
    ).toMatch(/^Entró hoy a las 2:47/);
    expect(visitOfQr(qrCode({ visitor_name: null }), NOW).name).toBe(
      "Visitante con datos borrados",
    );
  });

  it("reads a pass's last day as the one before its closing midnight", () => {
    const window = { valid_from: "2026-12-13T05:00:00Z", valid_until: "2026-12-15T05:00:00Z" };
    const pass = visitOfPass(tempPass(window), NOW);
    expect(pass.state).toBe("active");
    expect(pass.detail).toBe("Pase temporal, del 13 de diciembre al 14 de diciembre");
    expect(visitOfPass(tempPass(window), new Date(window.valid_until)).state).toBe("expired");
    expect(visitOfPass(tempPass({ ...window, status: "void" }), NOW).state).toBe("void");
    const single = { ...window, valid_until: "2026-12-14T05:00:00Z" };
    expect(visitOfPass(tempPass(single), NOW).detail).toBe("Pase temporal, 13 de diciembre");
  });

  it("lists both kinds together, the newest first", () => {
    const all = visitsOf(
      [
        qrCode({ id: "old", issued_at: "2026-12-01T00:00:00Z" }),
        qrCode({ id: "new", issued_at: "2026-12-13T00:00:00Z" }),
      ],
      [tempPass({ id: "mid", issued_at: "2026-12-10T00:00:00Z" })],
      NOW,
    );
    expect(all.map((visit) => visit.id)).toEqual(["new", "mid", "old"]);
  });
});

describe("the gate log in the resident's words", () => {
  it.each([
    [
      { kind: "entry", via: "qr" },
      "Entró un visitante",
      "Con código de un día, Portería principal",
    ],
    [{ kind: "exit", via: "pass" }, "Salió un visitante", "Con pase temporal, Portería principal"],
    [
      { kind: "entry", via: "authorized" },
      "Entró un visitante",
      "Autorizado por citófono, Portería principal",
    ],
    [{ kind: "exit", via: "household" }, "Salió una persona de la unidad", "Portería principal"],
    [{ kind: "package", via: "package" }, "Llegó un paquete", "Portería principal"],
    [{ kind: "handover", via: "package" }, "Se entregó un paquete", "Portería principal"],
    [{ kind: "entry", via: "something new" }, "Entró un visitante", "Portería principal"],
  ])("reads %o", (over, title, detail) => {
    expect(describeMovement(movement(over))).toEqual({ title, detail });
  });

  it("groups by the day it was in Bogotá, not in UTC", () => {
    const groups = byDay([
      movement({ event_id: "a", occurred_at: "2026-12-14T03:00:00Z" }),
      movement({ event_id: "b", occurred_at: "2026-12-13T15:00:00Z" }),
      movement({ event_id: "c", occurred_at: "2026-12-13T02:00:00Z" }),
    ]);
    expect(groups.map(({ day, entries }) => [day, entries.length])).toEqual([
      ["2026-12-13", 2],
      ["2026-12-12", 1],
    ]);
  });
});

describe("leases", () => {
  it("reads the last day and the state from the dates and the mark", () => {
    expect(lease("2026-01-01", "2027-07-01")).toMatchObject({
      end: "2027-06-30",
      state: "running",
    });
    // 90 days before it ends the owner is asked; at 91 not yet.
    expect(lease("2026-01-01", "2027-03-14")).toMatchObject({ daysLeft: 90, state: "ending" });
    expect(lease("2026-01-01", "2027-03-15")).toMatchObject({ daysLeft: 91, state: "running" });
    expect(lease("2026-12-14", "2027-01-14")).toMatchObject({ started: false, state: "coming" });
    expect(lease("2026-01-01", "2027-01-01", true)).toMatchObject({ state: "marked" });
    // The day it starts it is running.
    expect(lease(TODAY, "2028-01-01")).toMatchObject({ started: true, state: "running" });
  });

  it("takes only the tenants who have an end", () => {
    const ending = { ...ME_OWNER, valid_until: "2027-01-01T05:00:00Z" };
    expect(leasesOf([ending, { ...TENANT, valid_until: null }], TODAY)).toEqual([]);
  });

  it("accepts a start from today to 90 days ahead and an end not before it", () => {
    expect(leaseDateErrors(TODAY, TODAY, TODAY)).toEqual([]);
    expect(leaseDateErrors("2027-03-13", "2027-12-31", TODAY)).toEqual([]);
    expect(leaseDateErrors("2027-03-14", "2027-12-31", TODAY)).toEqual(["start"]);
    expect(leaseDateErrors("2026-12-12", "2027-12-31", TODAY)).toEqual(["start"]);
    expect(leaseDateErrors("2026-12-20", "2026-12-19", TODAY)).toEqual(["end"]);
    expect(leaseDateErrors(TODAY, "", TODAY)).toEqual(["end"]);
    expect(leaseDateErrors("", "", TODAY)).toEqual(["start", "end"]);
  });

  it("offers each person only what the backend lets them do", () => {
    expect(mayDo("owner", [ME_OWNER])).toEqual({
      addHousehold: true,
      addTenant: true,
      full: false,
    });
    expect(mayDo("owner", [ME_OWNER, TENANT])).toMatchObject({
      addHousehold: false,
      addTenant: false,
    });
    expect(mayDo("owner", [ME_OWNER, { ...TENANT, not_renewing: true }]).addTenant).toBe(true);
    expect(mayDo("tenant", [TENANT])).toMatchObject({ addHousehold: true, addTenant: false });
    expect(mayDo("household", [ME_OWNER])).toMatchObject({ addHousehold: false, addTenant: false });
    const four = [CHILD, CHILD, CHILD, CHILD];
    expect(mayDo("owner", four)).toMatchObject({ addHousehold: false, full: true });
    expect(mayDo("household", four).full).toBe(false);
    // Only the household counts, not the owners.
    expect(mayDo("owner", [ME_OWNER, CHILD, CHILD, CHILD])).toMatchObject({ full: false });
  });
});

describe("a new person", () => {
  it("asks an adult for a document and an address, and a minor for neither", () => {
    expect(personErrors(EMPTY_PERSON)).toEqual(["name", "document", "email"]);
    expect(personErrors({ ...EMPTY_PERSON, minor: true })).toEqual(["name"]);
    const adult = { ...EMPTY_PERSON, fullName: " Ana ", documentNumber: " 1 ", email: "a@b.co " };
    expect(personErrors(adult)).toEqual([]);
    expect(personErrors({ ...adult, fullName: " ", documentNumber: " " })).toEqual([
      "name",
      "document",
    ]);
    expect(personErrors({ ...adult, email: "ana.gomez@correo.com.co" })).toEqual([]);
    for (const email of ["a@b", "ana gomez@b.co", "ana@b.co dos"]) {
      expect(personErrors({ ...adult, email })).toEqual(["email"]);
    }
    expect(personDataOf(adult)).toEqual({
      full_name: "Ana",
      is_minor: false,
      document_type: "CC",
      document_number: "1",
      email: "a@b.co",
    });
    // What was typed before choosing "Menor de edad" stays on the device.
    expect(personDataOf({ ...adult, minor: true })).toEqual({ full_name: "Ana", is_minor: true });
  });
});

describe("refusals", () => {
  const p = texts.problems;

  it("says each one in Spanish, by what was asked", () => {
    expect(describeProblem(new NetworkError(new Error("x")), "issue")).toBe(p.offline);
    expect(describeProblem(new Error("x"), "issue")).toBe(p.unknown);
    expect(describeProblem(refusal(401), "load")).toBe(p.sessionEnded);
    expect(describeProblem(refusal(403), "load")).toBe(p.forbidden);
    expect(describeProblem(refusal(404), "void")).toBe(p.notFound);
    expect(describeProblem(refusal(409), "issue")).toBe(p.conflict.issue);
    expect(describeProblem(refusal(422), "lease")).toBe(p.refused.lease);
    expect(describeProblem(refusal(429), "issue")).toBe(p.tooMany);
    expect(describeProblem(refusal(500), "load")).toBe(p.unknown);
    expect(sessionEnded(refusal(401))).toBe(true);
    expect(sessionEnded(refusal(403))).toBe(false);
  });
});
