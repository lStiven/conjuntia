import { Link, useParams } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { useListGatesCommunitiesCommunityIdGatesGet } from "../../api/generated/gatehouse/gatehouse";
import type { GateResponse } from "../../api/generated/model";
import { useMyStandingCommunitiesCommunityIdMeGet } from "../../api/generated/residents/residents";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import "../communities/communities.css";
import { useChosenGate } from "./chosenGate";
import "./gatehouse.css";
import { GateChoice, GateSwitcher } from "./GateSwitcher";
import { LoadFailure, Notice } from "./parts";
import { operateProblem } from "./problem";
import { texts } from "./texts";

const t = texts.door;

/** Where the gate staff works: the gate of this device, and what the person may do there. */
export interface Place {
  readonly communityId: string;
  readonly gate: GateResponse;
  readonly gates: readonly GateResponse[];
  readonly onGate: (gateId: string) => void;
  readonly manages: boolean;
  /** A platform administrator who only reads: they see, they do not register. */
  readonly reads: boolean;
}

/**
 * A screen that needs to know which gate the device is at (the door, the packages, the log):
 * it asks once if nobody has said, and then shows the screen.
 */
export function AtGate(screen: { title: string; children: (place: Place) => ReactNode }) {
  const { communityId } = useParams({ from: "/c/$communityId" });
  return <GateOf key={communityId} communityId={communityId} {...screen} />;
}

function GateOf({
  communityId,
  title,
  children,
}: {
  communityId: string;
  title: string;
  children: (place: Place) => ReactNode;
}) {
  const gates = useListGatesCommunitiesCommunityIdGatesGet(communityId);
  const standing = useMyStandingCommunitiesCommunityIdMeGet(communityId);
  const [gate, choose] = useChosenGate(communityId, gates.data ?? []);
  const manages = standing.data?.permissions.includes("units.manage") === true;

  if (gate !== undefined && standing.data !== undefined) {
    return children({
      communityId,
      gate,
      gates: gates.data ?? [],
      onGate: choose,
      manages,
      reads: standing.data.read_only,
    });
  }
  return (
    <GateFrame title={title}>
      {gates.isPending && (
        <SkeletonStatus label={t.loading} className="panel">
          <Skeleton height="56px" />
          <Skeleton height="56px" />
        </SkeletonStatus>
      )}
      {gates.isLoadingError && (
        <LoadFailure problem={operateProblem(gates.error)} onRetry={() => void gates.refetch()} />
      )}
      {gates.data?.length === 0 && (
        <Notice shape="info">{manages ? texts.gates.emptyManager : texts.gates.emptyStaff}</Notice>
      )}
      {gates.data !== undefined && gates.data.length > 1 && (
        <section className="panel" aria-label={t.choose}>
          <h2>{t.choose}</h2>
          <GateChoice gates={gates.data} current={null} onPick={choose} />
        </section>
      )}
      {manages && gates.data !== undefined && <GatesLink communityId={communityId} />}
    </GateFrame>
  );
}

/** The title of a gate screen and, once it is known, the gate it works for. */
export function GateFrame({
  title,
  place,
  children,
}: {
  title: string;
  place?: Place;
  children: ReactNode;
}) {
  const heading = usePageHeading(title);
  return (
    <div className="units door-step">
      <h1 ref={heading} tabIndex={-1}>
        {title}
      </h1>
      {place !== undefined && (
        <GateSwitcher gate={place.gate} gates={place.gates} onGate={place.onGate} />
      )}
      {children}
    </div>
  );
}

export function GatesLink({ communityId }: { communityId: string }) {
  return (
    <p className="crumb">
      <Link to="/c/$communityId/porteria/porterias" params={{ communityId }}>
        {t.seeGates}
      </Link>
    </p>
  );
}
