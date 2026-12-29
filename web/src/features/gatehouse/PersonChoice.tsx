import { useId } from "react";
import { useUnitResidentsCommunitiesCommunityIdUnitsUnitIdResidentsGet } from "../../api/generated/gatehouse/gatehouse";
import type { ResidentResponse } from "../../api/generated/model";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { initials } from "../people";
import { LoadFailure, Notice } from "./parts";
import { operateProblem } from "./problem";
import { texts } from "./texts";

const t = texts.form;

/** Why a person is chosen: to authorise a visit, to cross the gate, or to take a package. */
export type Purpose = "authorise" | "cross" | "receive";

const LEGENDS: Readonly<Record<Purpose, string>> = {
  authorise: t.whoAuthorised,
  cross: t.who,
  receive: t.whoReceives,
};

/**
 * An adult of the unit: who authorises by intercom, crosses or takes a package. When someone must authorise,
 * whoever may not is shown and cannot be chosen (author, 2026-12-23); the backend checks again.
 */
export function PersonChoice({
  communityId,
  unitId,
  purpose,
  personId,
  onPick,
}: {
  communityId: string;
  unitId: string;
  purpose: Purpose;
  personId: string | null;
  onPick: (person: ResidentResponse) => void;
}) {
  const id = useId();
  const people = useUnitResidentsCommunitiesCommunityIdUnitsUnitIdResidentsGet(communityId, unitId);
  const authorising = purpose === "authorise";
  const note = authorising ? t.authoriseNote : t.whoNote;

  if (people.isPending) {
    return (
      <SkeletonStatus label={t.loadingPeople} className="panel person-choice">
        <Skeleton className="skeleton-line" width="min(12rem, 60%)" />
        {["70%", "55%"].map((width) => (
          <div key={width} className="person-option" aria-hidden="true">
            <Skeleton className="skeleton-round" width="20px" height="20px" />
            <Skeleton className="skeleton-round" width="40px" height="40px" />
            <Skeleton className="skeleton-line" width={width} />
          </div>
        ))}
      </SkeletonStatus>
    );
  }
  if (people.data === undefined) {
    return (
      <LoadFailure
        problem={operateProblem(people.error, t.notFound)}
        onRetry={() => void people.refetch()}
      />
    );
  }
  if (people.data.length === 0) {
    return <Notice shape="info">{t.noPeople}</Notice>;
  }
  return (
    <fieldset className="panel person-choice" aria-describedby={`${id}-note`}>
      <legend>{LEGENDS[purpose]}</legend>
      {people.data.map((person) => {
        const barred = authorising && !person.can_authorise;
        return (
          <label key={person.person_id} className="person-option">
            <input
              type="radio"
              name={`${id}-person`}
              checked={person.person_id === personId}
              disabled={barred}
              onChange={() => onPick(person)}
            />
            <span className="person-avatar" aria-hidden="true">
              {initials(person.full_name)}
            </span>
            <span>
              <strong>{person.full_name}</strong> {barred && <small>{t.cannotAuthorise}</small>}
            </span>
          </label>
        );
      })}
      {authorising && !people.data.some((person) => person.can_authorise) && (
        <Notice shape="warn">{t.nobodyAuthorises}</Notice>
      )}
      <p id={`${id}-note`} className="muted">
        {note}
      </p>
    </fieldset>
  );
}
