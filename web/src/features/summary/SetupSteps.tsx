import { Link } from "@tanstack/react-router";
import { TodoRow, type Reach } from "./Matters";
import { texts } from "./texts";

const t = texts.setup;

/**
 * A community just created has a beginning, not matters: what to do and in which order. The
 * second step offers no button until there are units, because each owner is registered in theirs.
 */
export function SetupSteps({
  reach,
  configures,
  units,
}: {
  reach: Reach;
  configures: boolean;
  /** How many units are loaded. */
  units: number;
}) {
  const { communityId, readOnly } = reach;
  const loaded = units > 0;
  return (
    <div className="summary-focus">
      <ol className="setup-steps">
        <TodoRow
          figure="1"
          title={t.units.title}
          action={
            !loaded && (
              <Link to="/c/$communityId/unidades" params={{ communityId }} className="btn main">
                {readOnly ? texts.see.units : t.units.action}
              </Link>
            )
          }
        >
          <p className="muted">{loaded ? t.units.done(units) : t.units.text}</p>
        </TodoRow>
        <TodoRow
          figure="2"
          title={t.owners.title}
          tone={loaded ? "" : "waiting"}
          action={
            loaded && (
              <Link to="/c/$communityId/residentes" params={{ communityId }} className="btn main">
                {readOnly ? texts.see.people : t.owners.action}
              </Link>
            )
          }
        >
          <p className="muted">{t.owners.text}</p>
        </TodoRow>
        {configures && (
          <TodoRow
            figure="3"
            title={t.staff.title}
            action={
              <Link to="/c/$communityId/roles" params={{ communityId }} className="btn">
                {readOnly ? texts.see.roles : t.staff.action}
              </Link>
            }
          >
            <p className="muted">{t.staff.text}</p>
          </TodoRow>
        )}
      </ol>
      {configures && (
        <p className="muted setup-rules">
          {t.rules}{" "}
          <Link to="/c/$communityId/reglas" params={{ communityId }}>
            {t.rulesLink}
          </Link>
        </p>
      )}
    </div>
  );
}
