import type { ReactNode } from "react";
import type { UnitPersonResponse } from "../../api/generated/model";
import { bogotaDay, initials } from "../people";
import { writtenDay } from "./dates";
import { texts } from "./texts";

const t = texts.people;

/** What the person is in the unit: their role and since when, or who registered them. */
function describePerson(
  person: UnitPersonResponse,
  people: readonly UnitPersonResponse[],
  me: string | null,
  today: string,
): string {
  if (person.kind !== "household") {
    const start = bogotaDay(new Date(person.valid_from));
    const say = start > today ? t.from : t.since;
    return say(t.kind[person.kind], writtenDay(start));
  }
  const sponsor = people.find((other) => other.person_id === person.sponsor_person_id);
  const parts: string[] = [t.kind.household];
  if (person.is_minor) {
    parts.push(t.minor);
  }
  if (person.sponsor_person_id !== null && person.sponsor_person_id === me) {
    parts.push(t.byYou);
  } else if (sponsor !== undefined) {
    parts.push(person.person_id === me ? t.byYour(sponsor.full_name) : t.by(sponsor.full_name));
  }
  return parts.join(", ");
}

/** One person of the unit. Names only: the backend sends no document and no address. */
export function PersonLine({
  person,
  people,
  me,
  today,
  children,
}: {
  person: UnitPersonResponse;
  people: readonly UnitPersonResponse[];
  me: string | null;
  today: string;
  children?: ReactNode;
}) {
  return (
    <li>
      <span className="mu-avatar" aria-hidden="true">
        {initials(person.full_name)}
      </span>
      <span className="mu-two">
        <strong>
          {person.full_name}
          {person.person_id === me && <span className="muted"> {t.you}</span>}
        </strong>
        <span className="muted">{describePerson(person, people, me, today)}</span>
      </span>
      {children}
    </li>
  );
}
