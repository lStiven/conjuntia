import { useDeferredValue, useId, useState } from "react";
import { useListPeopleCommunitiesCommunityIdPeopleGet } from "../../api/generated/residents/residents";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import { statusOf } from "./problem";
import { texts } from "./texts";

const t = texts.add;

export interface PickedPerson {
  readonly id: string;
  readonly name: string;
}

/**
 * Chooses someone already registered: type part of the name, then pick from the matches. The
 * list is the backend's (`GET /people`, adults only, needs `community.configure`), so a minor is
 * never offered and a 403 says so instead of failing silently.
 */
export function PersonPicker({
  communityId,
  value,
  onChange,
  withAccount,
  label = t.pick,
}: {
  communityId: string;
  value: PickedPerson | null;
  onChange: (person: PickedPerson | null) => void;
  /** Keep only people with (true) or without (false) an account; omit for everyone. */
  withAccount?: boolean;
  label?: string;
}) {
  const id = useId();
  const [typed, setTyped] = useState("");
  const query = useDeferredValue(typed.trim());
  const people = useListPeopleCommunitiesCommunityIdPeopleGet(
    communityId,
    { q: query, limit: 20, ...(withAccount === undefined ? {} : { with_account: withAccount }) },
    { query: { enabled: query.length > 0 } },
  );
  const forbidden = people.isError && statusOf(people.error) === 403;

  return (
    <div className="picker">
      <label className="field" htmlFor={`${id}-q`}>
        {t.pickSearch}
        <input
          id={`${id}-q`}
          type="search"
          value={typed}
          maxLength={200}
          autoComplete="off"
          onChange={(event) => {
            setTyped(event.target.value);
            onChange(null);
          }}
        />
      </label>
      {forbidden ? (
        <p className="muted">{t.pickForbidden}</p>
      ) : query.length === 0 ? (
        <p className="muted">{t.pickNone}</p>
      ) : people.isPending ? (
        <SkeletonStatus label={t.pickLoading} className="field">
          {label}
          <Skeleton height="48px" />
        </SkeletonStatus>
      ) : people.isError ? (
        <p className="muted">{texts.directory.failed}</p>
      ) : people.data.items.length === 0 ? (
        <p className="muted">{withAccount === true ? t.pickEmptyWithAccount : t.pickEmpty}</p>
      ) : (
        <label className="field" htmlFor={`${id}-s`}>
          {label}
          <select
            id={`${id}-s`}
            value={value?.id ?? ""}
            onChange={(event) => {
              const found = people.data.items.find((item) => item.id === event.target.value);
              onChange(found === undefined ? null : { id: found.id, name: found.full_name });
            }}
          >
            <option value="">{t.pickChoose}</option>
            {people.data.items.map((item) => (
              <option key={item.id} value={item.id}>
                {item.full_name}
              </option>
            ))}
          </select>
        </label>
      )}
    </div>
  );
}
