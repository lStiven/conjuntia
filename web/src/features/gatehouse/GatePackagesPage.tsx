import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";
import {
  getPendingPackagesCommunitiesCommunityIdGatePackagesGetQueryKey,
  useGateUnitsCommunitiesCommunityIdGateUnitsGet,
  usePendingPackagesCommunitiesCommunityIdGatePackagesGet,
} from "../../api/generated/gatehouse/gatehouse";
import type { GateUnitResponse, PackageResponse } from "../../api/generated/model";
import { NavIcon } from "../../components/panel-nav/NavIcon";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { momentOf } from "../my-unit";
import { bogotaDay } from "../people";
import { AtGate, GateFrame, type Place } from "./AtGate";
import { DeliverPanel } from "./DeliverPanel";
import { Done, LoadFailure } from "./parts";
import { operateProblem } from "./problem";
import { ReceivePackage } from "./ReceivePackage";
import { texts } from "./texts";

const t = texts.packages;
/** The most the backend gives in one answer. */
const LIMIT = 100;
const PARAMS = { limit: LIMIT };

/** Screen 3.3, the packages waiting at the gatehouse (mockup "MC · 11"): receive and hand over. */
export function GatePackagesPage() {
  return <AtGate title={t.title}>{(place) => <GatePackages place={place} />}</AtGate>;
}

function readAgain(queryClient: QueryClient, communityId: string) {
  return queryClient.invalidateQueries({
    queryKey: getPendingPackagesCommunitiesCommunityIdGatePackagesGetQueryKey(communityId),
  });
}

function GatePackages({ place }: { place: Place }) {
  const { communityId, gate } = place;
  const queryClient = useQueryClient();
  const [receiving, setReceiving] = useState(false);
  const [news, setNews] = useState<string | null>(null);

  if (receiving) {
    return (
      <ReceivePackage
        communityId={communityId}
        gate={gate}
        onSaved={(unit) => {
          setNews(t.saved(unit));
          setReceiving(false);
        }}
        // The answer may be lost and the package saved: the list tells.
        onSettled={() => void readAgain(queryClient, communityId)}
        onCancel={() => setReceiving(false)}
      />
    );
  }
  return (
    <Waiting
      place={place}
      news={news}
      onNews={setNews}
      onReceive={() => {
        setNews(null);
        setReceiving(true);
      }}
    />
  );
}

function Waiting({
  place,
  news,
  onNews,
  onReceive,
}: {
  place: Place;
  news: string | null;
  onNews: (news: string | null) => void;
  onReceive: () => void;
}) {
  const { communityId, reads } = place;
  const queryClient = useQueryClient();
  const packages = usePendingPackagesCommunitiesCommunityIdGatePackagesGet(communityId, PARAMS);
  const units = useGateUnitsCommunitiesCommunityIdGateUnitsGet(communityId);
  const [giving, setGiving] = useState<PackageResponse | null>(null);
  const told = useRef<HTMLOutputElement>(null);
  // After the title took the focus, or the panel gave it back.
  useEffect(() => {
    if (news !== null) {
      told.current?.focus();
    }
  }, [news]);
  const error = packages.isLoadingError
    ? packages.error
    : units.isLoadingError
      ? units.error
      : null;
  const unitOf = (entry: PackageResponse) => units.data?.find((unit) => unit.id === entry.unit_id);

  /** The package is no longer here: it leaves the list at once, and the list is read again. */
  function gone(entry: PackageResponse, words: string) {
    queryClient.setQueryData<PackageResponse[]>(
      getPendingPackagesCommunitiesCommunityIdGatePackagesGetQueryKey(communityId, PARAMS),
      (list) => list?.filter((other) => other.id !== entry.id),
    );
    void readAgain(queryClient, communityId);
    setGiving(null);
    onNews(words);
  }

  return (
    <GateFrame title={t.title} place={place}>
      {news !== null && <Done ref={told}>{news}</Done>}
      {error !== null && (
        <LoadFailure
          problem={operateProblem(error)}
          onRetry={() => {
            void packages.refetch();
            void units.refetch();
          }}
        />
      )}
      {error === null && (packages.data === undefined || units.data === undefined) && (
        <SkeletonStatus label={t.loading} className="panel">
          <Skeleton height="56px" />
          <Skeleton height="56px" />
          <Skeleton height="56px" />
        </SkeletonStatus>
      )}
      {packages.data !== undefined && units.data !== undefined && (
        <WaitingList
          packages={packages.data}
          unitOf={unitOf}
          onGive={
            reads
              ? null
              : (entry) => {
                  onNews(null);
                  setGiving(entry);
                }
          }
        />
      )}
      {!reads && (
        <div className="door-end">
          <button type="button" className="btn main door-big" onClick={onReceive}>
            <NavIcon name="plus" />
            {t.receive}
          </button>
        </div>
      )}
      {giving !== null && (
        <DeliverPanel
          communityId={communityId}
          entry={giving}
          unitName={nameOf(unitOf(giving))}
          onDelivered={(person) => gone(giving, t.delivered(person, nameOf(unitOf(giving))))}
          onAlready={() => gone(giving, t.already)}
          onClose={() => setGiving(null)}
        />
      )}
    </GateFrame>
  );
}

const nameOf = (unit: GateUnitResponse | undefined) =>
  unit === undefined ? texts.unknownUnit : texts.unit(unit.tower, unit.number);

function WaitingList({
  packages,
  unitOf,
  onGive,
}: {
  packages: readonly PackageResponse[];
  unitOf: (entry: PackageResponse) => GateUnitResponse | undefined;
  onGive: ((entry: PackageResponse) => void) | null;
}) {
  const id = useId();
  const [today] = useState(() => bogotaDay(new Date()));
  const [typed, setTyped] = useState("");
  const wanted = typed.trim().toLocaleLowerCase("es-CO");
  const shown = packages.filter((entry) =>
    (unitOf(entry)?.number ?? "").toLocaleLowerCase("es-CO").startsWith(wanted),
  );
  const full = packages.length >= LIMIT;

  if (packages.length === 0) {
    return (
      <section className="panel" aria-label={t.waiting}>
        <p className="muted">{t.none}</p>
      </section>
    );
  }
  return (
    <>
      <div className="field">
        <label htmlFor={`${id}-search`}>{t.search}</label>
        <input
          id={`${id}-search`}
          value={typed}
          autoComplete="off"
          onChange={(event) => setTyped(event.target.value)}
        />
      </div>
      <section className="panel" aria-labelledby={id}>
        <div className="panel-head">
          <h2 id={id}>{t.waiting}</h2>
          <span className="muted">{full ? t.oldest(LIMIT) : t.count(packages.length)}</span>
        </div>
        <ul className="gate-rows package-rows">
          {shown.map((entry) => {
            const unit = nameOf(unitOf(entry));
            return (
              <li key={entry.id}>
                <div>
                  <strong>{unit}</strong>
                  <span className="muted">
                    {entry.description} · {momentOf(entry.received_at, today)}
                  </span>
                </div>
                {onGive !== null && (
                  <button
                    type="button"
                    className="btn"
                    aria-label={t.giveThis(entry.description, unit)}
                    onClick={() => onGive(entry)}
                  >
                    {t.give}
                  </button>
                )}
              </li>
            );
          })}
        </ul>
        <output className="muted">{shown.length === 0 && t.noMatch}</output>
        {full && <p className="muted">{t.full}</p>}
      </section>
    </>
  );
}
