import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  getUnitResidentsCommunitiesCommunityIdUnitsUnitIdResidentsGetQueryKey,
  useDeliverPackageCommunitiesCommunityIdGatePackagesPackageIdDeliverPost,
} from "../../api/generated/gatehouse/gatehouse";
import type { PackageResponse, ResidentResponse } from "../../api/generated/model";
import { ApiError } from "../../api/client";
import { SidePanel } from "../../components/side-panel/SidePanel";
import { ProblemNotice } from "./parts";
import { PersonChoice } from "./PersonChoice";
import { deliverProblem } from "./problem";
import { texts } from "./texts";

const t = texts.packages;

/** Who takes a package: an adult of its unit. A second delivery is refused by the backend. */
export function DeliverPanel({
  communityId,
  entry,
  unitName,
  onDelivered,
  onAlready,
  onClose,
}: {
  communityId: string;
  entry: PackageResponse;
  unitName: string;
  onDelivered: (person: string) => void;
  onAlready: () => void;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const [person, setPerson] = useState<ResidentResponse | null>(null);
  const delivery = useDeliverPackageCommunitiesCommunityIdGatePackagesPackageIdDeliverPost();

  function deliver(to: ResidentResponse) {
    delivery.mutate(
      { communityId, packageId: entry.id, data: { person_id: to.person_id } },
      {
        onSuccess: () => onDelivered(to.full_name),
        onError: (error) => {
          const status = error instanceof ApiError ? error.status : 0;
          if (status === 409) {
            onAlready();
          } else if (status === 422) {
            // The person left the unit since the list was read.
            setPerson(null);
            void queryClient.invalidateQueries({
              queryKey: getUnitResidentsCommunitiesCommunityIdUnitsUnitIdResidentsGetQueryKey(
                communityId,
                entry.unit_id,
              ),
            });
          }
        },
      },
    );
  }

  return (
    <SidePanel
      title={t.toWhom}
      closeLabel={t.close}
      onClose={onClose}
      footer={
        <button
          type="button"
          className="btn main door-big"
          disabled={person === null || delivery.isPending}
          onClick={() => person !== null && deliver(person)}
        >
          {delivery.isPending ? t.giving : t.give}
        </button>
      }
    >
      <p className="muted">
        {unitName} · {entry.description}
      </p>
      {/* While it is being sent nothing changes: what is confirmed is what was sent. */}
      <fieldset className="door-fields" disabled={delivery.isPending}>
        <PersonChoice
          communityId={communityId}
          unitId={entry.unit_id}
          purpose="receive"
          personId={person?.person_id ?? null}
          onPick={(picked) => {
            delivery.reset();
            setPerson(picked);
          }}
        />
      </fieldset>
      {delivery.error !== null && <ProblemNotice problem={deliverProblem(delivery.error)} />}
    </SidePanel>
  );
}
