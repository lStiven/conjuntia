import { useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { useId, useRef, useState, type SubmitEvent } from "react";
import {
  getListGatesCommunitiesCommunityIdGatesGetQueryKey,
  useCreateGateCommunitiesCommunityIdGatesPost,
  useListGatesCommunitiesCommunityIdGatesGet,
} from "../../api/generated/gatehouse/gatehouse";
import type { GateResponse } from "../../api/generated/model";
import { useMyStandingCommunitiesCommunityIdMeGet } from "../../api/generated/residents/residents";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import "../communities/communities.css";
import "./gatehouse.css";
import { GateGlyph, LoadFailure, ProblemNotice } from "./parts";
import { createProblem, loadProblem } from "./problem";
import { texts } from "./texts";

const t = texts.gates;

const NAME_MAX_LENGTH = 100;

/**
 * Screen 3.1, the community's gates (mockup "MC · 11"), reached from the door (author, 2026-12-23).
 * Whoever operates the gatehouse sees the
 * list; the form is offered to the administration (`units.manage`), where the mockup draws it. That is
 * a convenience: the backend lets anyone with `gatehouse.operate` create a gate.
 */
export function GatesPage() {
  const { communityId } = useParams({ from: "/c/$communityId/porteria/porterias" });
  const gates = useListGatesCommunitiesCommunityIdGatesGet(communityId);
  const standing = useMyStandingCommunitiesCommunityIdMeGet(communityId);
  const heading = usePageHeading(t.title);
  const creates =
    standing.data?.permissions.includes("units.manage") === true && !standing.data.read_only;

  return (
    <div className="units">
      <header className="units-head">
        <p className="crumb">
          <Link to="/c/$communityId/porteria" params={{ communityId }}>
            {texts.back}
          </Link>
        </p>
        <h1 ref={heading} tabIndex={-1}>
          {t.title}
        </h1>
        <p>{t.intro}</p>
      </header>
      <section className="panel gate-card" aria-labelledby="gates">
        <div className="panel-head">
          <h2 id="gates">{t.list}</h2>
          {gates.data !== undefined && <span className="muted">{t.count(gates.data.length)}</span>}
        </div>
        {gates.isPending && <GatesSkeleton />}
        {gates.isLoadingError && (
          <LoadFailure problem={loadProblem(gates.error)} onRetry={() => void gates.refetch()} />
        )}
        {gates.data !== undefined && <GateList gates={gates.data} creates={creates} />}
        {creates && !gates.isLoadingError && (
          <NewGate key={communityId} communityId={communityId} />
        )}
      </section>
    </div>
  );
}

function GateList({ gates, creates }: { gates: readonly GateResponse[]; creates: boolean }) {
  if (gates.length === 0) {
    return (
      <p className="notice info">
        <StateShape shape="info" />
        <span>{creates ? t.emptyManager : t.emptyStaff}</span>
      </p>
    );
  }
  return (
    <ul className="gate-rows">
      {gates.map((gate) => (
        <li key={gate.id}>
          <GateGlyph />
          <strong>{gate.name}</strong>
        </li>
      ))}
    </ul>
  );
}

function GatesSkeleton() {
  return (
    <SkeletonStatus label={t.loading}>
      <ul className="gate-rows" aria-hidden="true">
        {["45%", "55%"].map((width) => (
          <li key={width}>
            <GateGlyph />
            <Skeleton className="skeleton-line" width={width} />
          </li>
        ))}
      </ul>
    </SkeletonStatus>
  );
}

function NewGate({ communityId }: { communityId: string }) {
  const id = useId();
  const field = useRef<HTMLInputElement>(null);
  const [name, setName] = useState("");
  const [missing, setMissing] = useState(false);
  const queryClient = useQueryClient();
  const readAgain = () =>
    queryClient.invalidateQueries({
      queryKey: getListGatesCommunitiesCommunityIdGatesGetQueryKey(communityId),
    });
  const creation = useCreateGateCommunitiesCommunityIdGatesPost({
    mutation: {
      onSuccess: () => {
        setName("");
        return readAgain();
      },
      // Someone else may have created it, or the answer was lost: the list tells.
      onError: () => {
        void readAgain();
      },
    },
  });

  function submit(event: SubmitEvent) {
    event.preventDefault();
    const written = name.trim();
    if (written === "") {
      setMissing(true);
      field.current?.focus();
      return;
    }
    creation.mutate({ communityId, data: { name: written } });
  }

  const problem = creation.error === null ? null : createProblem(creation.error);
  const nameError = missing
    ? texts.problems.nameMissing
    : problem?.remedy === "rename"
      ? problem.message
      : null;

  return (
    <form className="field gate-form" onSubmit={submit} noValidate>
      <label htmlFor={id}>{t.name}</label>
      <div className="gate-line">
        <input
          ref={field}
          id={id}
          value={name}
          maxLength={NAME_MAX_LENGTH}
          autoComplete="off"
          readOnly={creation.isPending}
          aria-invalid={nameError !== null}
          aria-describedby={nameError === null ? `${id}-note` : `${id}-error ${id}-note`}
          onChange={(event) => {
            setMissing(false);
            creation.reset();
            setName(event.target.value);
          }}
        />
        <button type="submit" className="btn main" disabled={creation.isPending}>
          {creation.isPending ? t.creating : t.create}
        </button>
      </div>
      {nameError !== null && (
        <p id={`${id}-error`} className="gate-error" role="alert">
          {nameError}
        </p>
      )}
      <span id={`${id}-note`} className="muted">
        {t.nameNote}
      </span>
      {problem !== null && problem.remedy !== "rename" && <ProblemNotice problem={problem} />}
      {creation.isSuccess && (
        <output className="notice ok">
          <StateShape shape="ok" />
          <span>{t.created(creation.data.name)}</span>
        </output>
      )}
    </form>
  );
}
