import { Link, useParams } from "@tanstack/react-router";
import { useState, type ComponentType } from "react";
import type { MyStanding } from "../../api/generated/model";
import { useMyStandingCommunitiesCommunityIdMeGet } from "../../api/generated/residents/residents";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { StateShape } from "../../components/shapes";
import { bogotaDay } from "../people";
import { Choice } from "./parts";
import { texts } from "./texts";
import { isTitular, myUnits, useChosenUnit, type MyUnit } from "./units";
import "../communities/communities.css";
import "./my-unit.css";

const t = texts.frame;

/** What every resident screen works with: one unit of one person, at one moment. */
export interface UnitContext {
  readonly communityId: string;
  readonly unit: MyUnit;
  readonly standing: MyStanding;
  /** Read once when the screen opens, so a re-render never moves a date under the reader. */
  readonly now: Date;
  readonly today: string;
}

/**
 * The frame of the resident's screens (stage 2, mockup "MC · 7"): the title, the unit it is
 * about and, for whoever has several, the way to another one. Each unit is its own screen (keyed
 * by it), so nothing half written for one unit is ever sent to another.
 */
export function UnitScreen({
  title,
  lead,
  back = false,
  titularsOnly = false,
  content: Content,
}: {
  title: string;
  lead?: string | ((unit: MyUnit) => string);
  back?: boolean;
  titularsOnly?: boolean;
  content: ComponentType<UnitContext>;
}) {
  const { communityId } = useParams({ from: "/c/$communityId" });
  const standing = useMyStandingCommunitiesCommunityIdMeGet(communityId);
  const heading = usePageHeading(title);
  const all = standing.data === undefined ? [] : myUnits(standing.data);
  const units = titularsOnly ? all.filter(isTitular) : all;
  const [unit, choose] = useChosenUnit(communityId, units);
  const [now] = useState(() => new Date());
  if (standing.data === undefined) {
    return null; // the shell shows loading and failures; it renders its screens only with this in
  }

  return (
    <div className="units my-unit">
      <header className="units-head">
        {back && (
          <nav aria-label="Ruta" className="crumb">
            <Link to="/c/$communityId/mi-unidad" params={{ communityId }}>
              {t.back}
            </Link>
          </nav>
        )}
        <h1 ref={heading} tabIndex={-1}>
          {title}
        </h1>
        {unit !== undefined && (
          <>
            <p>
              {texts.roles[unit.kind]}, {t.unit(unit.tower, unit.number)}
            </p>
            {lead !== undefined && <p>{typeof lead === "string" ? lead : lead(unit)}</p>}
          </>
        )}
      </header>
      {unit === undefined ? (
        <p className="notice info">
          <StateShape shape="info" />
          <span>{all.length === 0 ? t.noUnit : t.titularsOnly}</span>
        </p>
      ) : (
        <>
          {units.length > 1 && (
            <Choice
              legend={t.pick}
              name="unit"
              className="mu-seg mu-units"
              options={units.map(({ id, tower, number }) => ({
                value: id,
                label: t.unit(tower, number),
              }))}
              value={unit.id}
              onChange={choose}
            />
          )}
          <div key={unit.id} className="mu-content">
            <Content
              communityId={communityId}
              unit={unit}
              standing={standing.data}
              now={now}
              today={bogotaDay(now)}
            />
          </div>
        </>
      )}
    </div>
  );
}
