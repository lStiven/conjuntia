import type {
  AssignmentResponse,
  PeoplePageResponse,
  RoleResponse,
  UnitResponse,
} from "../../api/generated/model";
import { distanceToHundred, sumCoefficients } from "../communities";
import { bogotaDay, leaseLastDay } from "../people";

/** How many days ahead a role that ends is announced (approved by the author, 2026-12-23). */
const ENDING_SOON_DAYS = 7;
const DAY_MS = 86_400_000;

export interface EndingRole {
  readonly id: string;
  readonly person: string;
  readonly role: string;
  /** The last calendar day it is in force, in Bogotá ("2026-12-27"). */
  readonly lastDay: string;
}

/** One thing that waits on the administration. A solved one is not built at all. */
export type Matter =
  | { readonly kind: "unreadable" }
  | {
      readonly kind: "coefficients";
      readonly total: string;
      readonly gap: string;
      readonly below: boolean;
      /** Null for whoever may not read the rules: the total is told, never judged. */
      readonly tolerance: string | null;
    }
  | { readonly kind: "accounts"; readonly without: number; readonly adults: number }
  | { readonly kind: "roles"; readonly ending: readonly EndingRole[] };

/**
 * The coefficients when they do not add up to 100 %. Inside the community's tolerance there is
 * nothing to solve; with the tolerance unknown, only an exact 100 % is.
 */
export function coefficientMatter(
  units: readonly UnitResponse[],
  tolerance: string | null,
): Matter | null {
  if (units.length === 0) {
    return null;
  }
  const total = sumCoefficients(units.map((unit) => unit.coefficient));
  const distance = total === null ? null : distanceToHundred(total, tolerance);
  if (total === null || distance === null) {
    return { kind: "unreadable" };
  }
  const { gap, below, withinTolerance } = distance;
  return (withinTolerance ?? gap === "0.000000")
    ? null
    : { kind: "coefficients", total, gap, below, tolerance };
}

export function accountMatter(without: number, adults: number): Matter | null {
  return without === 0 ? null : { kind: "accounts", without, adults };
}

/** The roles whose last day is at most seven days from today, the nearest first. */
export function roleMatter(
  assignments: readonly AssignmentResponse[],
  roles: readonly RoleResponse[],
  now: Date,
): Matter | null {
  const limit = bogotaDay(new Date(now.getTime() + ENDING_SOON_DAYS * DAY_MS));
  const ending = assignments
    .flatMap((assignment) =>
      assignment.valid_until === null
        ? []
        : [
            {
              id: assignment.id,
              person: assignment.person_full_name,
              role: roles.find((role) => role.id === assignment.role_id)?.name ?? "",
              lastDay: leaseLastDay(assignment.valid_until),
            },
          ],
    )
    .filter((role) => role.lastDay <= limit)
    .toSorted((a, b) => a.lastDay.localeCompare(b.lastDay));
  return ending.length === 0 ? null : { kind: "roles", ending };
}

/**
 * Whether nobody has been registered beyond the people who hold a role. The API does not count
 * owners, so this is how the start knows that the step "register the owners" is still ahead.
 */
export function onlyStaff(
  people: PeoplePageResponse,
  assignments: readonly AssignmentResponse[],
): boolean {
  const staff = new Set(assignments.map((assignment) => assignment.person_id));
  return people.total + people.unlisted_household_members <= staff.size;
}
