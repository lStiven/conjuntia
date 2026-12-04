import { StateShape } from "../../components/shapes";
import { Icon } from "./Icon";
import { texts } from "./texts";

/** The little screens of "Un día en el conjunto". Illustrations with example data only. */

export function VisitScene() {
  const t = texts.visuals.visit;
  return (
    <figure className="ui" aria-label={t.label}>
      <h4>{t.heading}</h4>
      <div className="qr">
        <svg className="code" viewBox="0 0 9 9" aria-hidden="true">
          <path d="M0 0h3v3H0zM6 0h3v3H6zM0 6h3v3H0z" fillRule="evenodd" />
          <path className="hole" d="M1 1h1v1H1zM7 1h1v1H7zM1 7h1v1H1z" />
          <path d="M4 0h1v1H4zM4 2h1v1H4zM3 4h2v1H3zM5 3h1v1H5zM6 4h1v2H6zM8 4h1v1H8zM4 6h1v3H4zM6 7h2v1H6zM8 6h1v1H8z" />
        </svg>
        <div className="kv">
          <b>{t.name}</b>
          <span>{t.unit}</span>
          <span>{t.validity}</span>
        </div>
      </div>
      <p className="state-tag ok">
        <StateShape shape="ok" />
        {t.used}
      </p>
    </figure>
  );
}

export function ParcelScene() {
  const t = texts.visuals.parcels;
  return (
    <figure className="ui" aria-label={t.label}>
      <h4>{t.heading}</h4>
      <div className="row slide" style={{ "--i": 0 }}>
        <Icon name="box" />
        <div>
          <b>{t.received}</b>
          <span>{t.receivedWhen}</span>
        </div>
      </div>
      <div className="row slide" style={{ "--i": 1 }}>
        <Icon name="check" />
        <div>
          <b>{t.delivered}</b>
          <span>{t.deliveredWhen}</span>
        </div>
      </div>
    </figure>
  );
}

/** The week's grid, row by row (morning, afternoon, evening) over five days. */
const SLOTS = [
  { key: "lun-am", state: "free" },
  { key: "mar-am", state: "taken" },
  { key: "mie-am", state: "free" },
  { key: "jue-am", state: "free" },
  { key: "sab-am", state: "taken" },
  { key: "lun-pm", state: "taken" },
  { key: "mar-pm", state: "free" },
  { key: "mie-pm", state: "free" },
  { key: "jue-pm", state: "taken" },
  { key: "sab-pm", state: "mine" },
  { key: "lun-nt", state: "free" },
  { key: "mar-nt", state: "free" },
  { key: "mie-nt", state: "taken" },
  { key: "jue-nt", state: "free" },
  { key: "sab-nt", state: "free" },
] as const;

export function BookingScene() {
  const t = texts.visuals.booking;
  return (
    <figure className="ui" aria-label={t.label}>
      <h4>{t.heading}</h4>
      <div className="week">
        {t.days.map((day) => (
          <em key={day}>{day}</em>
        ))}
        {SLOTS.map((slot) => (
          <i key={slot.key} className={slot.state === "free" ? undefined : slot.state} />
        ))}
      </div>
      <p className="state-tag ok">
        <StateShape shape="ok" />
        {t.approved}
      </p>
    </figure>
  );
}

export function VoteScene() {
  const t = texts.visuals.vote;
  return (
    <figure className="ui" aria-label={t.label}>
      <h4>{t.heading}</h4>
      <p className="question">{t.question}</p>
      <div className="bars">
        {t.options.map((option) => (
          <div key={option.name} className="bar-row">
            <span>{option.name}</span>
            <span className="track">
              <span className="fill" style={{ width: `${String(option.share)}%` }} />
            </span>
            <span>{option.share} %</span>
          </div>
        ))}
      </div>
      <p className="state-tag ok">
        <StateShape shape="ok" />
        {t.quorum}
      </p>
    </figure>
  );
}
