import type { UnitPersonResponse } from "../../api/generated/model";
import { bogotaDay, leaseLastDay } from "../people";
import { addDays, daysBetween } from "./dates";

/** The backend asks the owner to confirm the renewal this many days before (2026-12-04). */
const ENDING_SOON_DAYS = 90;
/** A lease starts today or up to this many days ahead (`MAX_LEASE_START_AHEAD`). */
export const START_AHEAD_DAYS = 90;
/** At most this many household members per unit, whoever registered them (rule 2). */
export const MAX_HOUSEHOLD = 4;

export type LeaseState = "running" | "ending" | "coming" | "marked";

export interface Lease {
  readonly id: string;
  readonly personId: string;
  readonly name: string;
  readonly start: string;
  /** The last day it is in force. */
  readonly end: string;
  readonly daysLeft: number;
  readonly started: boolean;
  readonly state: LeaseState;
}

/** The unit's leases, running or to come. A tenancy always has an end (residents rules). */
export function leasesOf(people: readonly UnitPersonResponse[], today: string): Lease[] {
  return people.flatMap((person) => {
    if (person.kind !== "tenant" || person.valid_until === null) {
      return [];
    }
    const start = bogotaDay(new Date(person.valid_from));
    const end = leaseLastDay(person.valid_until);
    const daysLeft = daysBetween(today, end);
    const started = start <= today;
    const state: LeaseState = person.not_renewing
      ? "marked"
      : !started
        ? "coming"
        : daysLeft <= ENDING_SOON_DAYS
          ? "ending"
          : "running";
    return [
      {
        id: person.id,
        personId: person.person_id,
        name: person.full_name,
        start,
        end,
        daysLeft,
        started,
        state,
      },
    ];
  });
}

export type LeaseDateError = "start" | "end";

/** What is wrong with a lease's dates, by field. The backend stays the truth. */
export function leaseDateErrors(start: string, end: string, today: string): LeaseDateError[] {
  const errors: LeaseDateError[] = [];
  if (start < today || start > addDays(today, START_AHEAD_DAYS)) {
    errors.push("start");
  }
  if (end === "" || end < start) {
    errors.push("end");
  }
  return errors;
}

/** Who the person may change in this unit (residents rules, "While a unit is leased"). */
export function mayDo(
  kind: "owner" | "tenant" | "household",
  people: readonly UnitPersonResponse[],
): { readonly addHousehold: boolean; readonly addTenant: boolean; readonly full: boolean } {
  const tenants = people.filter((person) => person.kind === "tenant");
  const registers = kind === "tenant" || (kind === "owner" && tenants.length === 0);
  const full = people.filter((person) => person.kind === "household").length >= MAX_HOUSEHOLD;
  return {
    addHousehold: registers && !full,
    // A successor is registered only once whoever rents now is marked as leaving.
    addTenant: kind === "owner" && tenants.every((tenant) => tenant.not_renewing),
    full: registers && full,
  };
}
