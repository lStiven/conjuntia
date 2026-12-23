import { ApiError } from "../../api/client";
import {
  useGetRulesCommunitiesCommunityIdRulesGet,
  useListRuleChangesCommunitiesCommunityIdRulesChangesGet,
  useListUnitsCommunitiesCommunityIdUnitsGet,
} from "../../api/generated/communities/communities";
import type { MyStanding } from "../../api/generated/model";
import {
  useListPeopleCommunitiesCommunityIdPeopleGet,
  useListRoleAssignmentsCommunitiesCommunityIdRoleAssignmentsGet,
  useListRolesCommunitiesCommunityIdRolesGet,
} from "../../api/generated/residents/residents";
import { accountMatter, coefficientMatter, onlyStaff, roleMatter, type Matter } from "./matters";

export type Topic = "coefficients" | "accounts" | "roles";

/** What one topic answered. One the person may not read is not in the list at all. */
export type Check =
  | { readonly topic: Topic; readonly state: "pending" }
  | {
      readonly topic: Topic;
      readonly state: "failed";
      readonly retry: () => void;
    }
  | { readonly topic: Topic; readonly state: "ready"; readonly matter: Matter | null };

interface Query {
  readonly isPending: boolean;
  readonly isError: boolean;
  readonly refetch: () => Promise<unknown>;
}

/** One topic out of the queries it needs: it fails if any fails and waits for all of them. */
function check(topic: Topic, queries: readonly Query[], matter: () => Matter | null): Check {
  const failed = queries.filter((query) => query.isError);
  if (failed.length > 0) {
    return {
      topic,
      state: "failed",
      retry: () => {
        for (const query of failed) {
          void query.refetch();
        }
      },
    };
  }
  return queries.some((query) => query.isPending)
    ? { topic, state: "pending" }
    : { topic, state: "ready", matter: matter() };
}

/** Everything the administrator's summary reads, by what the person's permissions allow. */
export function useSummary(communityId: string, standing: MyStanding, now: Date) {
  const manages = standing.permissions.includes("units.manage");
  const configures = standing.permissions.includes("community.configure");
  const configuring = { query: { enabled: configures } };

  const units = useListUnitsCommunitiesCommunityIdUnitsGet(communityId, {
    query: { enabled: manages },
  });
  const rules = useGetRulesCommunitiesCommunityIdRulesGet(communityId, configuring);
  const changes = useListRuleChangesCommunitiesCommunityIdRulesChangesGet(communityId, configuring);
  // Only the totals are read, so a page of one person is enough.
  const adults = useListPeopleCommunitiesCommunityIdPeopleGet(
    communityId,
    { limit: 1 },
    configuring,
  );
  const without = useListPeopleCommunitiesCommunityIdPeopleGet(
    communityId,
    { limit: 1, with_account: false },
    configuring,
  );
  const assignments = useListRoleAssignmentsCommunitiesCommunityIdRoleAssignmentsGet(
    communityId,
    configuring,
  );
  const roles = useListRolesCommunitiesCommunityIdRolesGet(communityId, configuring);

  const checks: Check[] = [];
  if (manages) {
    checks.push(
      check("coefficients", configures ? [units, rules] : [units], () =>
        coefficientMatter(units.data ?? [], rules.data?.coefficient_tolerance ?? null),
      ),
    );
  }
  if (configures) {
    checks.push(
      check("accounts", [adults, without], () =>
        accountMatter(without.data?.total ?? 0, adults.data?.total ?? 0),
      ),
      check("roles", [assignments, roles], () =>
        roleMatter(assignments.data ?? [], roles.data ?? [], now),
      ),
    );
  }

  // The first step is done only when the coefficients add up; until then that is the matter.
  const unitsDone = checks.some(
    (entry) => entry.topic === "coefficients" && entry.state === "ready" && entry.matter === null,
  );
  const noOwners =
    unitsDone &&
    adults.data !== undefined &&
    assignments.data !== undefined &&
    onlyStaff(adults.data, assignments.data);

  return {
    manages,
    configures,
    checks,
    units,
    adults,
    changes,
    loading: checks.some((entry) => entry.state === "pending"),
    /** A community that is still being set up has steps ahead, not matters. */
    setup: units.data?.length === 0 || noOwners,
    sessionEnded: [units, rules, changes, adults, without, assignments, roles].some(
      ({ error }) => error instanceof ApiError && error.status === 401,
    ),
  };
}

export type Summary = ReturnType<typeof useSummary>;
