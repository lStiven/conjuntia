import { useId } from "react";
import { StateShape } from "../../components/shapes";
import { texts } from "./texts";
import type { Pill, PreviewCard } from "./types";

/** A state pill: its shape tells the state as well as its color. */
export function StatePill({ pill }: { pill: Pill }) {
  return (
    <span className={`pill ${pill.tone}`}>
      <StateShape shape={pill.tone} />
      {pill.text}
    </span>
  );
}

/** The mark of a card with example data on a screen that also shows real data. */
export function SampleTag() {
  return (
    <span className="sample-tag">
      <StateShape shape="pending" />
      {texts.sampleTag}
    </span>
  );
}

/** A button that does nothing yet: visible so the screen reads whole, disabled so it is honest. */
function InertButton({ label, main = false }: { label: string; main?: boolean }) {
  return (
    <button
      type="button"
      className={main ? "btn sm main" : "btn sm"}
      disabled
      title={texts.disabledAction}
    >
      {label}
    </button>
  );
}

/**
 * One card of example data. `sample` adds the "Ejemplo" tag, for cards that sit beside real
 * ones; on a preview screen the banner already says it for the whole page.
 */
export function PreviewCardView({ card, sample = false }: { card: PreviewCard; sample?: boolean }) {
  const titleId = useId();
  return (
    <section className={`card preview-card span-${card.span}`} aria-labelledby={titleId}>
      <div className="preview-card-head">
        <h2 id={titleId}>{card.title}</h2>
        {sample ? (
          <SampleTag />
        ) : (
          card.aside !== undefined && <span className="muted">{card.aside}</span>
        )}
      </div>
      <CardBody card={card} />
      {card.note !== undefined && <p className="preview-note">{card.note}</p>}
    </section>
  );
}

function CardBody({ card }: { card: PreviewCard }) {
  switch (card.kind) {
    case "rows":
      return (
        <ul className="preview-rows">
          {card.rows.map((row) => (
            <li key={row.title}>
              <div>
                <strong>{row.title}</strong>
                {row.sub !== undefined && <span className="muted">{row.sub}</span>}
                {row.pill !== undefined && <StatePill pill={row.pill} />}
              </div>
              {row.action !== undefined && <InertButton label={row.action} />}
            </li>
          ))}
        </ul>
      );
    case "table":
      return (
        <div className="preview-table">
          <table>
            <caption className="sr-only">{card.caption}</caption>
            <thead>
              <tr>
                {card.columns.map((column) => (
                  <th
                    key={column.label}
                    scope="col"
                    className={column.numeric === true ? "num" : undefined}
                  >
                    {column.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {card.rows.map((row) => (
                <tr
                  key={row.map((cell) => (typeof cell === "string" ? cell : cell.text)).join("|")}
                >
                  {row.map((cell, index) => (
                    <td
                      key={card.columns[index]?.label ?? index}
                      className={card.columns[index]?.numeric === true ? "num" : undefined}
                    >
                      {typeof cell === "string" ? cell : <StatePill pill={cell} />}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    case "facts":
      return (
        <dl className="preview-facts">
          {card.facts.map((fact) => (
            <div key={fact.term}>
              <dt>{fact.term}</dt>
              <dd>{fact.value}</dd>
            </div>
          ))}
        </dl>
      );
    case "stat":
      return (
        <div className="preview-stat">
          <p className="mid">
            {card.figure}
            {card.unit !== undefined && <small> {card.unit}</small>}
          </p>
          <p className="muted">{card.sub}</p>
          {card.meter !== undefined && (
            <div className="meter" aria-hidden="true">
              <i style={{ width: card.meter }} />
            </div>
          )}
          {card.split !== undefined && (
            <>
              <div className="split" aria-hidden="true">
                <i className="good" style={{ flexGrow: card.split.good }} />
                <i className="owed" style={{ flexGrow: card.split.owed }} />
              </div>
              <span className="sr-only">{texts.splitLabel(card.split.good, card.split.owed)}</span>
            </>
          )}
          {card.keys !== undefined && (
            <p className="split-keys">
              {card.keys.map((key, index) => (
                <span key={key} className={index === 0 ? "k-ok" : "k-owed"}>
                  {key}
                </span>
              ))}
            </p>
          )}
          {card.callout !== undefined && (
            <p className={`notice ${card.callout.tone}`}>
              <StateShape shape={card.callout.tone} />
              <span>
                <strong>{card.callout.strong}</strong> {card.callout.text}
              </span>
            </p>
          )}
        </div>
      );
    case "feed":
      return (
        <ul className="preview-feed">
          {card.items.map((item) => (
            <li key={`${item.time}-${item.text}`}>
              <span className="muted">{item.time}</span>
              <div>
                {item.who !== undefined && <strong>{item.who} </strong>}
                {item.who === undefined ? <strong>{item.text}</strong> : item.text}
                {item.pill !== undefined && <StatePill pill={item.pill} />}
                {item.sub !== undefined && <span className="muted">{item.sub}</span>}
              </div>
            </li>
          ))}
        </ul>
      );
    case "events":
      return (
        <ul className="preview-events">
          {card.items.map((item) => (
            <li key={`${item.day}-${item.title}`}>
              <span className="when" aria-hidden="true">
                <b>{item.day}</b>
                <span>{item.month}</span>
              </span>
              <div>
                <strong>
                  <span className="sr-only">
                    {item.day} {item.month}:{" "}
                  </span>
                  {item.title}
                </strong>
                <span className="muted">{item.sub}</span>
                {item.pill !== undefined && <StatePill pill={item.pill} />}
              </div>
            </li>
          ))}
        </ul>
      );
    case "todo":
      return (
        <ul className="preview-todo">
          {card.items.map((item) => (
            <li key={item.title}>
              <span className="num-big">{item.count.toLocaleString("es-CO")}</span>
              <div>
                <strong>{item.title}</strong>
                <span className="muted">{item.sub}</span>
                <StatePill pill={item.pill} />
              </div>
              <InertButton label={item.action} />
            </li>
          ))}
        </ul>
      );
    case "people":
      return (
        <div className="preview-people">
          {card.groups.map((group) => (
            <div key={group.title}>
              <h3>
                {group.title} <span className="muted">{group.note}</span>
              </h3>
              <ul>
                {group.people.map((person) => (
                  <li key={person.name} className="person">
                    <span className="avatar" aria-hidden="true">
                      {person.initials}
                    </span>
                    <strong>{person.name}</strong>
                    <span className="muted">{person.role}</span>
                    <StatePill pill={person.pill} />
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      );
    case "form":
      return (
        <form className="preview-form" onSubmit={(event) => event.preventDefault()}>
          <fieldset disabled>
            <legend className="sr-only">{card.title}</legend>
            {card.fields.map((field) => (
              <label key={field.label} className="field">
                {field.label}
                {field.multiline === true ? (
                  <textarea defaultValue={field.value} rows={3} />
                ) : (
                  <input type="text" defaultValue={field.value} />
                )}
              </label>
            ))}
            <div>
              <button type="submit" className="btn sm main" title={texts.disabledAction}>
                {card.submit}
              </button>
            </div>
          </fieldset>
        </form>
      );
    // `default` only so the function always returns (consistent-return); the type is "today".
    case "today":
    default:
      return (
        <ul className="preview-today">
          {card.items.map((item) => (
            <li key={item.title}>
              <div>
                <strong>{item.title}</strong>
                <span className="muted">{item.sub}</span>
              </div>
              {item.action !== undefined && <InertButton label={item.action} main />}
            </li>
          ))}
        </ul>
      );
  }
}
