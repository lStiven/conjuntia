import { createPortal } from "react-dom";
import type { ItemResponse } from "../../api/generated/model";
import { StateShape } from "../../components/shapes";
import { SidePanel } from "../../components/side-panel/SidePanel";
import { dayOf, instantMoment } from "./dates";
import { texts } from "./texts";

const t = texts.detail;

function Act({ at, name, platform }: { at: string; name: string | null; platform: boolean }) {
  return (
    <dd>
      {instantMoment(at)}
      <span className="muted">{t.by(platform ? t.platform : (name ?? t.someone))}</span>
    </dd>
  );
}

/**
 * Everything the community keeps about one outstanding item, and who recorded and closed it. It
 * only reads: closing stays in the unit's list. Drawn in the body, because the screen is a
 * container and would hold a fixed card inside it.
 */
export function ItemDetail({
  item,
  unit,
  onClose,
}: {
  item: ItemResponse;
  /** "Torre 2, apto 504". */
  unit: string;
  onClose: () => void;
}) {
  const open = item.valid_until === null;
  return createPortal(
    <SidePanel
      title={texts.kinds[item.kind]}
      onClose={onClose}
      closeLabel={t.close}
      footer={
        <button type="button" className="btn main" onClick={onClose}>
          {t.back}
        </button>
      }
    >
      <dl className="item-detail">
        <div>
          <dt>{t.unit}</dt>
          <dd>{unit}</dd>
        </div>
        <div>
          <dt>{t.reason}</dt>
          <dd>{item.reason}</dd>
        </div>
        <div>
          <dt>{t.incurred}</dt>
          <dd>{dayOf(item.incurred_on)}</dd>
        </div>
        <div>
          <dt>{t.state}</dt>
          <dd>
            <span className={`state-tag ${open ? "warn" : "ok"}`}>
              <StateShape shape={open ? "warn" : "ok"} />
              {open ? texts.unit.open : t.closed}
            </span>
          </dd>
        </div>
        <div>
          <dt>{t.opened}</dt>
          <Act at={item.valid_from} name={item.opened_by_name} platform={item.opened_by_platform} />
        </div>
        {item.valid_until !== null && (
          <div>
            <dt>{t.closed}</dt>
            <Act
              at={item.valid_until}
              name={item.closed_by_name}
              platform={item.closed_by_platform}
            />
          </div>
        )}
      </dl>
    </SidePanel>,
    document.body,
  );
}
