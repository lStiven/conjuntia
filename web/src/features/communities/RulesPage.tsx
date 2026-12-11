import { useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { useState } from "react";
import { ApiError, NetworkError } from "../../api/client";
import {
  getGetRulesCommunitiesCommunityIdRulesGetQueryKey,
  getListRuleChangesCommunitiesCommunityIdRulesChangesGetQueryKey,
  useChangeRulesCommunitiesCommunityIdRulesPatch,
  useGetRulesCommunitiesCommunityIdRulesGet,
  useListRuleChangesCommunitiesCommunityIdRulesChangesGet,
} from "../../api/generated/communities/communities";
import type { RuleName, RulesResponse } from "../../api/generated/model";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import "./communities.css";
import {
  FREQUENCIES,
  RULE_FIELDS,
  RULE_GROUPS,
  changeRequest,
  changedFields,
  isWellFormed,
  refusedRules,
  shownValue,
  type Drafts,
  type RuleField,
} from "./rules";
import { texts } from "./texts";

const t = texts.rules;

const CHANGED_ON = new Intl.DateTimeFormat("es-CO", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "America/Bogota",
});

function statusOf(error: unknown): number | null {
  return error instanceof ApiError ? error.status : null;
}

/** A value as a person reads it: "Sí", "Anual", "0,050 %", "15". */
function readable(field: RuleField | undefined, value: string): string {
  if (field?.kind === "bool") {
    return value === "true" ? t.yes : t.no;
  }
  if (field?.kind === "frequency") {
    const frequency = FREQUENCIES.find((entry) => entry === value);
    return frequency === undefined ? value : t.frequencies[frequency];
  }
  return field?.kind === "decimal" ? `${value.replace(".", ",")} %` : value;
}

/**
 * Screen 1.5 (approved Fase 1 mockup): the community's configurable rules, grouped as in the
 * mockup, and their history. Only the rules that change are sent; the backend checks every range
 * and its refusal marks the rule it names.
 */
export function RulesPage() {
  const { communityId } = useParams({ from: "/c/$communityId/reglas" });
  const rules = useGetRulesCommunitiesCommunityIdRulesGet(communityId);
  const heading = usePageHeading(t.title);

  return (
    <div className="units rules">
      <nav aria-label="Ruta" className="crumb">
        <Link to="/c/$communityId" params={{ communityId }}>
          {t.back}
        </Link>
      </nav>
      <header className="units-head">
        <h1 ref={heading} tabIndex={-1}>
          {t.title}
        </h1>
        <p>{t.intro}</p>
      </header>
      {rules.isPending && (
        <SkeletonStatus label={t.loading} className="rules-grid">
          {Array.from({ length: 4 }, (_, index) => (
            <div key={index} className="panel">
              <Skeleton width="30%" height="20px" />
              <Skeleton height="44px" />
              <Skeleton height="44px" />
            </div>
          ))}
        </SkeletonStatus>
      )}
      {rules.isError && <LoadFailure error={rules.error} onRetry={rules.refetch} />}
      {rules.isSuccess && (
        <>
          <RulesForm key={communityId} communityId={communityId} rules={rules.data} />
          <History communityId={communityId} />
        </>
      )}
    </div>
  );
}

function LoadFailure({ error, onRetry }: { error: unknown; onRetry: () => unknown }) {
  const status = statusOf(error);
  const message =
    status === 401
      ? t.sessionEnded
      : status === 403
        ? t.forbidden
        : status === 404 || status === 422
          ? t.notFound
          : t.loadFailed;
  return (
    <>
      <p className="notice warn" role="alert">
        <StateShape shape="warn" />
        <span>{message}</span>
      </p>
      <div className="actions">
        {status === 401 ? (
          <Link to="/ingresar" className="btn main">
            {t.signIn}
          </Link>
        ) : (
          status !== 403 &&
          status !== 404 &&
          status !== 422 && (
            <button type="button" className="btn" onClick={() => void onRetry()}>
              {t.retry}
            </button>
          )
        )}
      </div>
    </>
  );
}

/** The Spanish message for what saving answered. */
function saveProblem(error: unknown, sentTolerance: boolean): string {
  if (error instanceof NetworkError) {
    return t.problems.offline;
  }
  const status = statusOf(error);
  if (status === 401) {
    return t.problems.sessionEnded;
  }
  if (status === 403) {
    return t.problems.forbidden;
  }
  if (status === 404) {
    return t.problems.notFound;
  }
  if (status === 409) {
    // One status, two causes the body does not tell apart in Spanish: say both when they apply.
    return sentTolerance ? t.problems.toleranceBelowTotal : t.problems.busy;
  }
  return status === 422 ? t.problems.refused : t.problems.unexpected;
}

function RulesForm({ communityId, rules }: { communityId: string; rules: RulesResponse }) {
  const queryClient = useQueryClient();
  const [drafts, setDrafts] = useState<Drafts>({});
  const [attempted, setAttempted] = useState(false);
  // Rules edited since the last answer: a refusal no longer marks them, the others keep theirs.
  const [touched, setTouched] = useState<ReadonlySet<RuleName>>(new Set());
  const change = useChangeRulesCommunitiesCommunityIdRulesPatch({
    mutation: {
      onSuccess: (answer) => {
        queryClient.setQueryData(
          getGetRulesCommunitiesCommunityIdRulesGetQueryKey(communityId),
          answer.rules,
        );
        void queryClient.invalidateQueries({
          queryKey: getListRuleChangesCommunitiesCommunityIdRulesChangesGetQueryKey(communityId),
        });
        setDrafts({});
        setAttempted(false);
      },
    },
  });

  const pending = changedFields(drafts, rules);
  const malformed = new Set(
    pending.filter((field) => !isWellFormed(field, drafts[field.rule] ?? "")).map((f) => f.rule),
  );
  const refused = new Set<RuleName>(
    change.error instanceof ApiError && change.error.status === 422
      ? refusedRules(change.error.body).filter((rule) => !touched.has(rule))
      : [],
  );
  const sentTolerance = change.variables?.data.coefficient_tolerance !== undefined;

  const value = (field: RuleField) => drafts[field.rule] ?? shownValue(field, rules);
  const edit = (rule: RuleName, next: string) => {
    setDrafts((current) => ({ ...current, [rule]: next }));
    setTouched((current) => new Set(current).add(rule));
  };
  const errorOf = (field: RuleField): string | null => {
    if (malformed.has(field.rule)) {
      return field.kind === "decimal" ? t.notDecimal : t.notWhole;
    }
    return refused.has(field.rule) ? t.outOfRange : null;
  };

  return (
    <form
      className="rules-form"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        if (malformed.size > 0) {
          setAttempted(true);
          return;
        }
        if (pending.length > 0 && !change.isPending) {
          setTouched(new Set());
          change.mutate({ communityId, data: changeRequest(pending, drafts) });
        }
      }}
    >
      {/* Nothing can be edited while a save is on its way: its answer clears the drafts. */}
      <fieldset className="rules-grid" disabled={change.isPending}>
        {RULE_GROUPS.map((group) => (
          <section key={group.id} className="panel" aria-labelledby={`rules-${group.id}`}>
            <h2 id={`rules-${group.id}`}>{t.groups[group.id]}</h2>
            <ul className="rules-list">
              {group.fields.map((field) => (
                <li key={field.rule}>
                  <RuleControl
                    field={field}
                    value={value(field)}
                    error={errorOf(field)}
                    onChange={(next) => edit(field.rule, next)}
                  />
                </li>
              ))}
            </ul>
          </section>
        ))}
      </fieldset>
      <SaveBar
        pending={pending}
        drafts={drafts}
        rules={rules}
        attempted={attempted && malformed.size > 0}
        saving={change.isPending}
        problem={change.isError ? saveProblem(change.error, sentTolerance) : null}
        signInInstead={statusOf(change.error) === 401}
        saved={change.isSuccess ? change.data.changed.length : null}
        onDiscard={() => {
          setDrafts({});
          setAttempted(false);
          change.reset();
        }}
      />
    </form>
  );
}

function RuleControl({
  field,
  value,
  error,
  onChange,
}: {
  field: RuleField;
  value: string;
  error: string | null;
  onChange: (next: string) => void;
}) {
  const text = t.fields[field.rule];
  const id = `rule-${field.rule}`;
  const described = [`${id}-hint`, error === null ? null : `${id}-error`]
    .filter((part) => part !== null)
    .join(" ");
  const errorLine = error !== null && (
    <span id={`${id}-error`} className="rule-error">
      <StateShape shape="warn" />
      {error}
    </span>
  );

  if (field.kind === "bool" || field.kind === "frequency") {
    const options =
      field.kind === "bool"
        ? [
            { value: "true", label: t.yes },
            { value: "false", label: t.no },
          ]
        : FREQUENCIES.map((frequency) => ({ value: frequency, label: t.frequencies[frequency] }));
    return (
      <fieldset className="rule-row" aria-describedby={described}>
        <legend className="rule-name">{text.label}</legend>
        <span id={`${id}-hint`} className="rule-hint">
          {text.hint}
        </span>
        {errorLine}
        <span className="rule-control rule-options">
          {options.map((option) => (
            <label key={option.value} className="rule-option">
              <input
                type="radio"
                name={id}
                value={option.value}
                checked={value === option.value}
                onChange={() => onChange(option.value)}
              />
              {option.label}
            </label>
          ))}
        </span>
      </fieldset>
    );
  }

  return (
    <div className="rule-row">
      <label htmlFor={id} className="rule-name">
        {text.label}
      </label>
      <span id={`${id}-hint`} className="rule-hint">
        {text.hint}
      </span>
      {errorLine}
      <span className="rule-control rule-number">
        <input
          id={id}
          inputMode={field.kind === "decimal" ? "decimal" : "numeric"}
          autoComplete="off"
          value={value}
          aria-describedby={described}
          aria-invalid={error === null ? undefined : true}
          onChange={(event) => onChange(event.currentTarget.value)}
        />
        <span className="rule-unit">{text.unit}</span>
      </span>
    </div>
  );
}

function SaveBar({
  pending,
  drafts,
  rules,
  attempted,
  saving,
  problem,
  signInInstead,
  saved,
  onDiscard,
}: {
  pending: readonly RuleField[];
  drafts: Drafts;
  rules: RulesResponse;
  attempted: boolean;
  saving: boolean;
  problem: string | null;
  signInInstead: boolean;
  saved: number | null;
  onDiscard: () => void;
}) {
  if (pending.length === 0) {
    return saved === null ? null : (
      <output className="notice ok">
        <StateShape shape="ok" />
        <span>{saved === 0 ? t.savedNothing : t.saved(saved)}</span>
      </output>
    );
  }
  return (
    <div className="rules-save">
      <div className="rules-save-text">
        <strong>{t.pending(pending.length)}</strong>
        <ul>
          {pending.map((field) => (
            <li key={field.rule}>
              {t.change(
                t.fields[field.rule].label,
                readable(field, shownValue(field, rules).replace(",", ".")),
                (drafts[field.rule] ?? "").trim() === ""
                  ? t.empty
                  : readable(field, (drafts[field.rule] ?? "").trim().replace(",", ".")),
              )}
            </li>
          ))}
        </ul>
        <span className="rule-hint">{t.pendingNote}</span>
      </div>
      {(attempted || problem !== null) && (
        <p className="notice warn rules-save-problem" role="alert">
          <StateShape shape="warn" />
          <span>{attempted ? t.fixFirst : problem}</span>
        </p>
      )}
      <div className="actions">
        {signInInstead && (
          <Link to="/ingresar" className="btn">
            {t.signIn}
          </Link>
        )}
        <button type="button" className="btn" onClick={onDiscard}>
          {t.discard}
        </button>
        <button type="submit" className="btn main" disabled={saving}>
          {saving ? t.saving : t.save}
        </button>
      </div>
    </div>
  );
}

function History({ communityId }: { communityId: string }) {
  const changes = useListRuleChangesCommunitiesCommunityIdRulesChangesGet(communityId);
  const h = t.history;
  return (
    <section className="panel" aria-labelledby="rules-history">
      <div className="panel-head">
        <h2 id="rules-history">{h.title}</h2>
        <span className="muted">{h.order}</span>
      </div>
      {changes.isPending && (
        <SkeletonStatus label={h.loading}>
          {Array.from({ length: 3 }, (_, index) => (
            <Skeleton key={index} height="18px" />
          ))}
        </SkeletonStatus>
      )}
      {changes.isError && (
        <>
          <p className="notice warn" role="alert">
            <StateShape shape="warn" />
            <span>{h.loadFailed}</span>
          </p>
          <div className="actions">
            <button type="button" className="btn" onClick={() => void changes.refetch()}>
              {t.retry}
            </button>
          </div>
        </>
      )}
      {changes.isSuccess && changes.data.length === 0 && (
        <p className="notice info">
          <StateShape shape="info" />
          <span>{h.empty}</span>
        </p>
      )}
      {changes.isSuccess && changes.data.length > 0 && (
        // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a scrollable area must be reachable by keyboard (WCAG 2.1.1)
        <section className="table-wrap" aria-label={h.caption} tabIndex={0}>
          <table>
            <caption className="sr-only">{h.caption}</caption>
            <thead>
              <tr>
                <th scope="col">{h.when}</th>
                <th scope="col">{h.rule}</th>
                <th scope="col">{h.before}</th>
                <th scope="col">{h.after}</th>
                <th scope="col">{h.who}</th>
              </tr>
            </thead>
            <tbody>
              {changes.data.map((row) => {
                const field = RULE_FIELDS.find((entry) => entry.rule === row.rule);
                return (
                  <tr key={row.id}>
                    <td>{CHANGED_ON.format(new Date(row.changed_at))}</td>
                    <td>{t.fields[row.rule].label}</td>
                    <td>{readable(field, row.previous_value)}</td>
                    <td>{readable(field, row.new_value)}</td>
                    <td>{row.by_platform ? h.byPlatform : h.byCommunity}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      )}
    </section>
  );
}
