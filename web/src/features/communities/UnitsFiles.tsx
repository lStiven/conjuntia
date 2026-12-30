import { useQueryClient } from "@tanstack/react-query";
import { ApiError } from "../../api/client";
import {
  getListUnitsCommunitiesCommunityIdUnitsGetQueryKey,
  useLoadUnitsCommunitiesCommunityIdUnitsPost,
  useUpdateCoefficientsCommunitiesCommunityIdUnitsPatch,
} from "../../api/generated/communities/communities";
import { CsvCard, FileRows } from "../../components/csv-card/CsvCard";
import { StateShape } from "../../components/shapes";
import { withComma } from "./coefficient";
import { describeFileError } from "./fileProblem";
import { texts as t } from "./texts";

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

/** The CSV that creates units; the ones that already exist are skipped and listed. */
export function LoadCard({ communityId, hasUnits }: { communityId: string; hasUnits: boolean }) {
  const load = useLoadUnitsCommunitiesCommunityIdUnitsPost({
    mutation: useRefreshUnits(communityId),
  });
  const { refused, lowerFirst } = t.upload;
  const tooMuch = (total: string) =>
    hasUnits ? `${refused.tooMuch(total)} ${lowerFirst}` : refused.tooMuch(total);
  return (
    <CsvCard
      id="units-load"
      title={t.upload.title}
      help={t.upload.help}
      submit={t.upload.submit}
      pending={load.isPending}
      problem={load.isError ? describeFileError(load.error, { ...refused, tooMuch }) : null}
      done={load.isSuccess}
      onPick={() => load.reset()}
      onSend={(file) => load.mutate({ communityId, data: file })}
      result={
        load.isSuccess ? (
          <div className="notice ok">
            <StateShape shape="ok" />
            <div>
              <p>
                <strong>{t.upload.done}.</strong>{" "}
                {load.data.units_created > 0
                  ? t.upload.created(load.data.units_created)
                  : t.upload.nothingNew}{" "}
                {t.upload.newTotal(withComma(load.data.total_coefficient))}
              </p>
              {load.data.skipped.length > 0 && (
                <>
                  <p>{t.upload.skipped(load.data.skipped.length)}</p>
                  <FileRows
                    rows={load.data.skipped.map((row) => ({
                      line: row.line,
                      unit: t.upload.skippedRow(row.tower, row.number),
                      detail: row.reason,
                    }))}
                  />
                </>
              )}
            </div>
          </div>
        ) : null
      }
    />
  );
}

/** The CSV that changes the coefficient of units that exist, all of them or none. */
export function UpdateCard({ communityId }: { communityId: string }) {
  const update = useUpdateCoefficientsCommunitiesCommunityIdUnitsPatch({
    mutation: useRefreshUnits(communityId),
  });
  return (
    <CsvCard
      id="units-update"
      title={t.update.title}
      help={t.update.help}
      submit={t.update.submit}
      pending={update.isPending}
      problem={update.isError ? describeFileError(update.error, t.update.refused) : null}
      done={update.isSuccess}
      onPick={() => update.reset()}
      onSend={(file) => update.mutate({ communityId, data: file })}
      result={
        update.isSuccess ? (
          <div className="notice ok">
            <StateShape shape="ok" />
            <p>
              <strong>{t.update.done}.</strong>{" "}
              {update.data.units_updated > 0
                ? t.update.updated(update.data.units_updated)
                : t.update.nothingChanged}{" "}
              {update.data.unchanged.length > 0 && t.update.unchanged(update.data.unchanged.length)}{" "}
              {t.upload.newTotal(withComma(update.data.total_coefficient))}
            </p>
          </div>
        ) : null
      }
    />
  );
}
