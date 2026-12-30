import { useQueryClient } from "@tanstack/react-query";
import { ApiError } from "../../api/client";
import {
  getListUnitsCommunitiesCommunityIdUnitsGetQueryKey,
  useLoadUnitsCommunitiesCommunityIdUnitsPost,
  useUpdateCoefficientsCommunitiesCommunityIdUnitsPatch,
} from "../../api/generated/communities/communities";
import type { UnitResponse } from "../../api/generated/model";
import { CsvCard } from "../../components/csv-card/CsvCard";
import type { CsvTask } from "../../components/csv-card/task";
import { withComma } from "./coefficient";
import { describeFileError } from "./fileProblem";
import { texts } from "./texts";
import { coefficientRows, reviewCreate, reviewUpdate, UNIT_COLUMNS } from "./unitsCsv";

const t = texts.files;

/** Reads the list again after a file was applied, or refused because the units changed. */
function useRefreshUnits(communityId: string) {
  const queryClient = useQueryClient();
  const refresh = () =>
    queryClient.invalidateQueries({
      queryKey: getListUnitsCommunitiesCommunityIdUnitsGetQueryKey(communityId),
    });
  return {
    onSuccess: refresh,
    // A 409 means another load or update holds the community, or the total would pass the
    // limit: either way the units probably changed.
    onError: async (error: unknown) => {
      if (error instanceof ApiError && error.status === 409) {
        await refresh();
      }
    },
  };
}

type Files = (
  communityId: string,
  units: readonly UnitResponse[],
  tolerance: string | null,
) => CsvTask;

/** The file that creates units; the ones that already exist are left as they are. */
const useCreate: Files = (communityId, units, tolerance) => {
  const load = useLoadUnitsCommunitiesCommunityIdUnitsPost({
    mutation: useRefreshUnits(communityId),
  });
  const { refused, lowerFirst } = t.create;
  const tooMuch = (total: string) =>
    units.length > 0 ? `${refused.tooMuch(total)} ${lowerFirst}` : refused.tooMuch(total);
  const answer = load.data;
  return {
    id: "create",
    label: t.create.label,
    help: t.create.help,
    columns: UNIT_COLUMNS,
    // Only the header: an example row would create a unit if it stayed.
    template: { label: t.create.template, fileName: t.create.templateFile, rows: [] },
    review: reviewCreate(units, tolerance),
    nothingDone: t.create.nothing,
    send: (file) => {
      load.mutate({ communityId, data: file });
    },
    pending: load.isPending,
    problem: load.isError ? describeFileError(load.error, { ...refused, tooMuch }) : null,
    done:
      answer === undefined
        ? null
        : () => ({
            title:
              answer.units_created > 0 ? t.create.done(answer.units_created) : t.create.doneNone,
            detail: [
              t.newTotal(withComma(answer.total_coefficient)),
              ...(answer.skipped.length > 0 ? [t.create.skipped(answer.skipped.length)] : []),
            ].join(" "),
          }),
    reset: load.reset,
  };
};

/** The file that changes the coefficient of units that exist, all of them or none. */
const useUpdate: Files = (communityId, units, tolerance) => {
  const update = useUpdateCoefficientsCommunitiesCommunityIdUnitsPatch({
    mutation: useRefreshUnits(communityId),
  });
  const answer = update.data;
  return {
    id: "update",
    label: t.update.label,
    help: t.update.help(units.length),
    columns: UNIT_COLUMNS,
    template: {
      label: t.update.template(units.length),
      fileName: t.update.templateFile,
      rows: coefficientRows(units),
    },
    review: reviewUpdate(units, tolerance),
    nothingDone: t.update.nothing,
    send: (file) => {
      update.mutate({ communityId, data: file });
    },
    pending: update.isPending,
    problem: update.isError ? describeFileError(update.error, t.update.refused) : null,
    done:
      answer === undefined
        ? null
        : () => ({
            title:
              answer.units_updated > 0 ? t.update.done(answer.units_updated) : t.update.doneNone,
            detail: t.newTotal(withComma(answer.total_coefficient)),
          }),
    reset: update.reset,
  };
};

/** Many units with one file: to create them or, once there are some, to change what they weigh. */
export function UnitsFiles({
  communityId,
  units,
  tolerance,
}: {
  communityId: string;
  units: readonly UnitResponse[];
  /** Null when this person may not read the rules. */
  tolerance: string | null;
}) {
  const create = useCreate(communityId, units, tolerance);
  const update = useUpdate(communityId, units, tolerance);
  return (
    <CsvCard
      id="units-files"
      title={t.title}
      tasks={units.length > 0 ? [create, update] : [create]}
    />
  );
}
