import type { UnitResponse } from "../../api/generated/model";
import { StateShape } from "../../components/shapes";
import { texts as t } from "./texts";
import { UnitBrowser } from "./UnitFinder";

/** The community's units, a page at a time; each one opens its people and its coefficient. */
export function UnitsList({
  communityId,
  units,
}: {
  communityId: string;
  units: readonly UnitResponse[];
}) {
  return (
    <section className="panel" aria-labelledby="units-list">
      <div className="panel-head">
        <h2 id="units-list">{t.list.title}</h2>
        <span className="muted">{t.units.count(units.length)}</span>
      </div>
      {units.length === 0 ? (
        <p className="notice info">
          <StateShape shape="info" />
          <span>{t.units.empty}</span>
        </p>
      ) : (
        <UnitBrowser communityId={communityId} units={units} />
      )}
    </section>
  );
}
