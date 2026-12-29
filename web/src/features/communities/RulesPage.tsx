import { useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { ApiError, NetworkError } from "../../api/client";
import { getSessionGeneration } from "../../auth/session";
import {
  getGetRulesCommunitiesCommunityIdRulesGetQueryKey,
  getListRuleChangesCommunitiesCommunityIdRulesChangesGetQueryKey,
  useChangeRulesCommunitiesCommunityIdRulesPatch,
  useGetRulesCommunitiesCommunityIdRulesGet,
  useListRuleChangesCommunitiesCommunityIdRulesChangesGet,
} from "../../api/generated/communities/communities";
import type { RuleName, RulesResponse } from "../../api/generated/model";
import { Deck, Slide } from "../../components/deck/Deck";
import { usePageHeading } from "../../components/page-heading/usePageHeading";
import { PHONE, useMediaQuery } from "../../components/panel-frame/useMediaQuery";
import { NavIcon, type NavIconName } from "../../components/panel-nav/NavIcon";
import { StateShape } from "../../components/shapes";
import { Skeleton, SkeletonStatus } from "../../components/skeleton/Skeleton";
import "./communities.css";
import { forgetDrafts, loadDrafts, storeDrafts } from "./drafts";
import {
  FREQUENCIES,
  RULE_COLUMNS,
  RULE_FIELDS,
  changeRequest,
  changedFields,
  hintOf,
  isChanged,
  isOutOfRange,
  isWellFormed,
  refusedRules,
  shownValue,
  type Drafts,
  type RuleField,
  type RuleGroupId,
} from "./rules";
import { texts } from "./texts";

const t = texts.rules;

const CHANGED_ON = new Intl.DateTimeFormat("es-CO", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "America/Bogota",
});

/** Each group's icon, from the menu's set. */
const GROUP_ICONS: Record<RuleGroupId, NavIconName> = {
  assemblies: "vote",
  lottery: "gift",
  residents: "users",
  gate: "shield",
  coefficients: "pie",
};

function statusOf(error: unknown): number | null {
  return error instanceof ApiError ? error.status : null;
}

/** A value as a person reads it: "Sí", "Anual", "0,050 %", "15 días". */
function readable(field: RuleField | undefined, value: string): string {
  const plain = value.trim().replace(",", ".");
  if (plain === "") {
    return t.empty;
  }
  if (field?.kind === "bool") {
    return plain === "true" ? t.yes : t.no;
  }
  if (field?.kind === "frequency") {
    const frequency = FREQUENCIES.find((entry) => entry === plain);
    return frequency === undefined ? plain : t.frequencies[frequency];
  }
  if (field?.kind === "int" && /^\d+$/.test(plain)) {
    return t.fields[field.rule].say(Number(plain));
  }
  return field?.kind === "decimal" ? `${plain.replace(".", ",")} %` : plain;
}

/** The read value split for display: the figure large, its unit small ("15" + "días"). */
function valueParts(field: RuleField, value: string): { figure: string; unit: string } {
  const text = readable(field, value);
  const match = /^(\d[\d,]*)\s(.+)$/.exec(text);
  return match?.[1] !== undefined && match[2] !== undefined
    ? { figure: match[1], unit: match[2] }
    : { figure: text, unit: "" };
}

/**
 * Screen 1.5 (approved Fase 1 mockup, redesigned 2026-12-11 with the author): the rules read
 * first, one row opens to edit, the pending changes show before and after beside the rules, and
 * one save sends only what changed. The backend checks every range; its refusal marks the rule.
 */
export function RulesPage() {
  const { communityId } = useParams({ from: "/c/$communityId/reglas" });
  const rules = useGetRulesCommunitiesCommunityIdRulesGet(communityId);
  const heading = usePageHeading(t.title);

  return (
    <div className="units rules">
      <header className="units-head">
        <h1 ref={heading} tabIndex={-1}>
          {t.title}
        </h1>
        <p>{t.intro}</p>
      </header>
      {rules.isPending && <RulesSkeleton />}
      {/* A refresh that fails for a passing reason keeps the form (and what is typed in it). The
          form is replaced when there are no rules at hand, or when the answer is final: the
          session ended or the person lost access, and the cached values must not stay on
          screen. What was typed is kept apart, in the session storage, and comes back. */}
      {rules.isError && (rules.data === undefined || isFinal(rules.error)) && (
        <LoadFailure error={rules.error} onRetry={rules.refetch} />
      )}
      {rules.data !== undefined && !(rules.isError && isFinal(rules.error)) && (
        <>
          {rules.isError && (
            <div role="alert">
              <p className="notice warn">
                <StateShape shape="warn" />
                <span>{t.loadFailed}</span>
              </p>
              <div className="actions">
                <button type="button" className="btn" onClick={() => void rules.refetch()}>
                  {t.retry}
                </button>
              </div>
            </div>
          )}
          <RulesForm key={communityId} communityId={communityId} rules={rules.data} />
        </>
      )}
    </div>
  );
}

/** An answer a retry cannot change: the session is over, or the community is no longer theirs. */
function isFinal(error: unknown): boolean {
  const status = statusOf(error);
  return status === 401 || status === 403 || status === 404 || status === 422;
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

/** How many pending changes the card lists before "y N más". */
const PENDING_LISTED = 3;

/** The mark on a rule the backend refused: what it did, and the range it accepts. */
function refusalOf(field: RuleField): string {
  if (field.kind === "int") {
    return `${t.outOfRange} ${t.between(field.min, field.max)}`;
  }
  return field.kind === "decimal" ? `${t.outOfRange} ${t.betweenDecimal}` : t.outOfRange;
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

/** What a value typed in the open row is missing, in Spanish, or null when it can be kept. */
function problemOf(field: RuleField, value: string): string | null {
  if (!isWellFormed(field, value)) {
    return field.kind === "decimal" ? t.notDecimal : t.notWhole;
  }
  return field.kind === "int" && isOutOfRange(field, value)
    ? t.between(field.min, field.max)
    : null;
}

function RulesForm({ communityId, rules }: { communityId: string; rules: RulesResponse }) {
  const queryClient = useQueryClient();
  const phone = useMediaQuery(PHONE);
  // Values kept with "Listo" and not saved yet; a rule equal to its saved value is never here.
  // They come back from the session storage after a reload or a visit to another screen.
  const [drafts, setDrafts] = useState<Drafts>(() => loadDrafts(communityId, rules));
  // How many came back, so the screen can say so until they are saved or discarded.
  const [restored, setRestored] = useState(() => Object.keys(drafts).length);
  // The groups the person opened by hand; a group with something going on is open anyway.
  const [shown, setShown] = useState<ReadonlySet<RuleGroupId>>(new Set(["assemblies"]));
  useEffect(() => {
    storeDrafts(communityId, drafts);
  }, [communityId, drafts]);
  // Rules kept since the last answer: a refusal no longer marks them, the others keep theirs.
  const [touched, setTouched] = useState<ReadonlySet<RuleName>>(new Set());
  // The one row open for editing and what is typed in it, kept only with "Listo".
  const [open, setOpen] = useState<{
    rule: RuleName;
    value: string;
    problem: string | null;
  } | null>(null);
  // What a save sent and the session it started in: the answer may arrive after this form is
  // gone (a visit to another screen), so it must not depend on the form's state or effects.
  const sent = useRef<{ drafts: Drafts; session: number }>({ drafts: {}, session: 0 });
  const change = useChangeRulesCommunitiesCommunityIdRulesPatch({
    mutation: {
      onSuccess: async (answer) => {
        // The saved values leave the remembered drafts at once; newer ones stay.
        forgetDrafts(communityId, sent.current.drafts);
        // An answer from an earlier session never reaches the next person's cache.
        if (sent.current.session === getSessionGeneration()) {
          const rulesKey = getGetRulesCommunitiesCommunityIdRulesGetQueryKey(communityId);
          // An older GET still on its way must not overwrite what was just saved.
          await queryClient.cancelQueries({ queryKey: rulesKey });
          queryClient.setQueryData(rulesKey, answer.rules);
          // What was just saved shows at once; the read then checks it against the server, so
          // a change made elsewhere meanwhile is not hidden behind the answer.
          void queryClient.invalidateQueries({ queryKey: rulesKey });
          void queryClient.invalidateQueries({
            queryKey: getListRuleChangesCommunitiesCommunityIdRulesChangesGetQueryKey(communityId),
          });
        }
        setDrafts({});
        setRestored(0);
        setOpen(null);
      },
      onError: (error) => {
        // No answer does not mean nothing was saved: read the rules and the history again, so
        // a retry is judged against what is there now.
        if (error instanceof NetworkError && sent.current.session === getSessionGeneration()) {
          void queryClient.invalidateQueries({
            queryKey: getGetRulesCommunitiesCommunityIdRulesGetQueryKey(communityId),
          });
          void queryClient.invalidateQueries({
            queryKey: getListRuleChangesCommunitiesCommunityIdRulesChangesGetQueryKey(communityId),
          });
        }
      },
    },
  });

  const pending = changedFields(drafts, rules);
  const refused = new Set<RuleName>(
    change.error instanceof ApiError && change.error.status === 422
      ? refusedRules(change.error.body).filter((rule) => !touched.has(rule))
      : [],
  );
  // After a save, the rows it changed say so until the next edit.
  const saved = new Set<RuleName>(
    change.isSuccess && pending.length === 0 ? change.data.changed : [],
  );
  const sentTolerance = change.variables?.data.coefficient_tolerance !== undefined;

  const keep = (field: RuleField, value: string) => {
    setDrafts((current) => {
      const next = { ...current };
      if (isChanged(field, value, rules)) {
        next[field.rule] = field.kind === "int" ? String(Number(value.trim())) : value.trim();
      } else {
        delete next[field.rule];
      }
      return next;
    });
    setTouched((current) => new Set(current).add(field.rule));
    if (change.isSuccess) {
      change.reset();
    }
  };
  const undo = (rule: RuleName) => {
    // An undone rule is no longer the value a refusal named: its mark goes with it.
    setTouched((current) => new Set(current).add(rule));
    setDrafts((current) => {
      const next = { ...current };
      delete next[rule];
      return next;
    });
  };

  return (
    <form
      className="rules-layout"
      aria-label={t.title}
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        // An open row holds a value not kept yet: "Listo" or "Cancelar" comes first.
        if (pending.length > 0 && !change.isPending && open === null) {
          setTouched(new Set());
          sent.current = { drafts, session: getSessionGeneration() };
          change.mutate({ communityId, data: changeRequest(pending, drafts) });
        }
      }}
    >
      <Deck label={t.title} by="tabs">
        {/* Nothing can be edited while a save is on its way: its answer clears the drafts. */}
        <fieldset className="rules-main deck-group" disabled={change.isPending}>
          {RULE_COLUMNS.map((column) => (
            <div key={column.map((group) => group.id).join()} className="rules-col deck-group">
              {column.map((group) => {
                const changes = group.fields.filter(
                  (field) => drafts[field.rule] !== undefined,
                ).length;
                // A group with a change, an open row, a refusal or a fresh save stays open: what
                // is going on is never hidden. The others open and close by hand.
                const busy =
                  changes > 0 ||
                  group.fields.some(
                    (field) =>
                      open?.rule === field.rule || refused.has(field.rule) || saved.has(field.rule),
                  );
                // On a phone each group is a card of its own, one swipe away: nothing to fold.
                const expanded = phone || busy || shown.has(group.id);
                return (
                  <Slide key={group.id} name={t.groups[group.id]}>
                    <section
                      className={`card rules-group${expanded ? "" : " is-collapsed"}`}
                      aria-labelledby={`rules-${group.id}`}
                    >
                      <div className="rules-group-head">
                        <span className="rules-group-icon">
                          <NavIcon name={GROUP_ICONS[group.id]} />
                        </span>
                        <h2 id={`rules-${group.id}`}>{t.groups[group.id]}</h2>
                        {changes > 0 && (
                          <span key={changes} className="pill info">
                            {t.groupChanges(changes)}
                          </span>
                        )}
                        {!phone && (
                          <button
                            type="button"
                            className="btn quiet rules-fold"
                            aria-label={`${expanded ? t.hideGroup : t.showGroup} ${t.groups[group.id]}`}
                            aria-expanded={expanded}
                            aria-controls={`rules-${group.id}-list`}
                            aria-disabled={busy}
                            onClick={() => {
                              if (!busy) {
                                setShown((current) => {
                                  const next = new Set(current);
                                  if (!next.delete(group.id)) {
                                    next.add(group.id);
                                  }
                                  return next;
                                });
                              }
                            }}
                          >
                            {expanded ? t.hideGroup : t.showGroup}
                            <span className="rules-fold-count" aria-hidden="true">
                              {t.rulesIn(group.fields.length)}
                            </span>
                          </button>
                        )}
                      </div>
                      <ul className="rules-list" id={`rules-${group.id}-list`} hidden={!expanded}>
                        {group.fields.map((field) => {
                          const draft = drafts[field.rule];
                          const isOpen = open?.rule === field.rule;
                          return (
                            <li key={field.rule}>
                              <RuleRow
                                field={field}
                                saved={shownValue(field, rules)}
                                draft={draft}
                                justSaved={saved.has(field.rule)}
                                locked={open !== null && !isOpen}
                                open={isOpen ? open : null}
                                error={refused.has(field.rule) ? refusalOf(field) : null}
                                onOpen={() =>
                                  setOpen({
                                    rule: field.rule,
                                    value: draft ?? shownValue(field, rules),
                                    problem: null,
                                  })
                                }
                                onType={(value) =>
                                  setOpen({ rule: field.rule, value, problem: null })
                                }
                                onDone={() => {
                                  if (open === null) {
                                    return;
                                  }
                                  const problem = problemOf(field, open.value);
                                  if (problem === null) {
                                    keep(field, open.value);
                                    setOpen(null);
                                  } else {
                                    setOpen({ ...open, problem });
                                  }
                                }}
                                onCancel={() => setOpen(null)}
                                onUndo={() => undo(field.rule)}
                              />
                            </li>
                          );
                        })}
                      </ul>
                    </section>
                  </Slide>
                );
              })}
            </div>
          ))}
        </fieldset>
        <div className="rules-aside deck-group">
          <Slide name={t.tabs.pending}>
            <Pending
              pending={pending}
              drafts={drafts}
              rules={rules}
              saving={change.isPending}
              editing={open !== null}
              problem={change.isError ? saveProblem(change.error, sentTolerance) : null}
              signInInstead={statusOf(change.error) === 401}
              saved={change.isSuccess ? change.data.changed.length : null}
              restored={restored}
              onUndo={undo}
              onDiscard={() => {
                setDrafts({});
                setRestored(0);
                setOpen(null);
                change.reset();
              }}
            />
          </Slide>
          <Slide name={t.tabs.history}>
            <History communityId={communityId} />
          </Slide>
        </div>
      </Deck>
      {pending.length > 0 && (
        <a className="rules-mbar" href="#rules-pending">
          <strong>{t.pending(pending.length)}</strong>
          <span>{t.review}</span>
        </a>
      )}
    </form>
  );
}

function PathIcon({ d, className }: { d: string; className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

const ICONS = {
  arrow: "M5 12h14M13 6l6 6-6 6",
  pen: "M15.2 3.8a2.3 2.3 0 0 1 3.3 3.3L8 17.6 3.5 19l1.4-4.5z",
  undo: "M9 14 4 9l5-5M4 9h10.5a5.5 5.5 0 0 1 0 11H11",
  minus: "M5 12h14",
  plus: "M12 5v14M5 12h14",
  check: "M4.5 12.5l4.5 4.5 10-10",
} as const;

/** Before and after, said aloud as "Antes: 15 días, ahora: 20 días". */
function BeforeAfter({ before, after }: { before: string; after: string }) {
  return (
    <span className="rules-ba">
      <span className="sr-only">{t.before} </span>
      <s>{before}</s>
      <PathIcon d={ICONS.arrow} className="rules-arrow" />
      <span className="sr-only"> {t.now} </span>
      <b>{after}</b>
    </span>
  );
}

/**
 * One rule. Read first: its value large, and "Editar". Open: its control, kept with "Listo" or
 * Enter and closed with "Cancelar" or Escape. Changed and not saved yet: tinted, the old value
 * struck through beside the new one, with "Deshacer".
 */
function RuleRow({
  field,
  saved,
  draft,
  justSaved,
  locked,
  open,
  error,
  onOpen,
  onType,
  onDone,
  onCancel,
  onUndo,
}: {
  field: RuleField;
  saved: string;
  draft: string | undefined;
  justSaved: boolean;
  locked: boolean;
  open: { value: string; problem: string | null } | null;
  error: string | null;
  onOpen: () => void;
  onType: (value: string) => void;
  onDone: () => void;
  onCancel: () => void;
  onUndo: () => void;
}) {
  const text = t.fields[field.rule];
  const id = `rule-${field.rule}`;
  const editButton = useRef<HTMLButtonElement>(null);
  const editor = useRef<HTMLDivElement>(null);
  const wasOpen = useRef(false);
  const isOpen = open !== null;

  // Focus follows the row: into its control when it opens, back to "Editar" when it closes.
  useEffect(() => {
    if (isOpen) {
      const control =
        editor.current?.querySelector<HTMLElement>("input:checked") ??
        editor.current?.querySelector<HTMLElement>("input");
      control?.focus();
    } else if (wasOpen.current) {
      editButton.current?.focus();
    }
    wasOpen.current = isOpen;
  }, [isOpen]);

  const changed = draft !== undefined;
  const shown = valueParts(field, draft ?? saved);
  const problem = open?.problem ?? error;
  const state = isOpen ? " is-open" : changed ? " is-changed" : justSaved ? " is-saved" : "";

  // Escape closes the row from any of its controls; Enter keeps it from a field or an option.
  const onKey = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      onCancel();
    } else if (
      event.key === "Enter" &&
      !event.nativeEvent.isComposing &&
      event.currentTarget instanceof HTMLInputElement
    ) {
      event.preventDefault();
      onDone();
    }
  };

  return (
    <div className={`rule-row${state}`}>
      <div className="rule-text">
        <span id={`${id}-name`} className="rule-name">
          {text.label}
        </span>
        <span id={`${id}-hint`} className="rule-hint">
          {hintOf(field)}
        </span>
        {problem !== null && (
          <span
            id={`${id}-error`}
            className="rule-error"
            role={open !== null && open.problem !== null ? "alert" : undefined}
          >
            <StateShape shape="warn" />
            {problem}
          </span>
        )}
      </div>

      {isOpen ? (
        <div ref={editor} className="rule-editor">
          <RuleEditor
            field={field}
            id={id}
            value={open.value}
            invalid={problem !== null}
            onChange={onType}
            onKey={onKey}
          />
          <span className="rule-was">
            {t.savedTag}: <b>{readable(field, saved)}</b>
          </span>
          <span className="rule-editor-actions">
            <button type="button" className="btn" onClick={onCancel} onKeyDown={onKey}>
              {t.cancel}
            </button>
            <button type="button" className="btn main" onClick={onDone} onKeyDown={onKey}>
              {t.done}
            </button>
          </span>
        </div>
      ) : (
        <div className="rule-read">
          <p className="rule-value">
            {/* The line above the value: what it was, or that it was just saved. */}
            {changed && (
              <span className="rule-before">
                <span className="sr-only">{t.before} </span>
                <s className="rule-old">{readable(field, saved)}</s>
                <PathIcon d={ICONS.arrow} className="rules-arrow" />
                <span className="sr-only"> {t.now} </span>
              </span>
            )}
            {justSaved && !changed && (
              <span className="pill ok">
                <PathIcon d={ICONS.check} className="rule-check" />
                {t.savedTag}
              </span>
            )}
            <span
              key={draft ?? "saved"}
              className={`rule-figure${shown.unit === "" && !/^\d/.test(shown.figure) ? " is-word" : ""}`}
            >
              {shown.figure}
              {shown.unit !== "" && <small> {shown.unit}</small>}
            </span>
          </p>
          <span className="rule-actions">
            {/* "Deshacer" keeps its place empty when there is nothing to undo, so every
                "Editar" lines up. */}
            {changed ? (
              <button
                type="button"
                className="btn quiet icon"
                aria-label={`${t.undo} ${text.label}`}
                title={t.undo}
                onClick={onUndo}
              >
                <PathIcon d={ICONS.undo} />
              </button>
            ) : (
              <span className="rule-slot" aria-hidden="true" />
            )}
            <button
              ref={editButton}
              type="button"
              className="btn quiet"
              disabled={locked}
              onClick={onOpen}
            >
              <PathIcon d={ICONS.pen} />
              {t.edit} <span className="sr-only">{text.label}</span>
            </button>
          </span>
        </div>
      )}
    </div>
  );
}

function RuleEditor({
  field,
  id,
  value,
  invalid,
  onChange,
  onKey,
}: {
  field: RuleField;
  id: string;
  value: string;
  invalid: boolean;
  onChange: (next: string) => void;
  onKey: (event: KeyboardEvent<HTMLElement>) => void;
}) {
  const text = t.fields[field.rule];
  // Each step remounts the number so it slides in from the side it came from.
  const [bump, setBump] = useState<{ count: number; up: boolean }>({ count: 0, up: true });
  const described = [`${id}-hint`, invalid ? `${id}-error` : null]
    .filter((part) => part !== null)
    .join(" ");

  if (field.kind === "bool" || field.kind === "frequency") {
    const options =
      field.kind === "bool"
        ? [
            { value: "true", label: t.yes },
            { value: "false", label: t.no },
          ]
        : FREQUENCIES.map((frequency) => ({ value: frequency, label: t.frequencies[frequency] }));
    return (
      <fieldset className="rule-options" aria-describedby={described}>
        <legend className="sr-only">{text.label}</legend>
        {options.map((option) => (
          <label key={option.value} className="rule-option">
            <input
              type="radio"
              name={id}
              value={option.value}
              checked={value === option.value}
              onChange={() => onChange(option.value)}
              onKeyDown={onKey}
            />
            {option.label}
          </label>
        ))}
      </fieldset>
    );
  }

  const input = (
    <input
      key={bump.count}
      id={id}
      className={bump.count === 0 ? undefined : bump.up ? "bump-up" : "bump-down"}
      inputMode={field.kind === "decimal" ? "decimal" : "numeric"}
      autoComplete="off"
      value={value}
      aria-labelledby={`${id}-name`}
      aria-describedby={described}
      aria-invalid={invalid ? true : undefined}
      onChange={(event) => onChange(event.currentTarget.value)}
      onKeyDown={onKey}
    />
  );
  if (field.kind === "decimal") {
    return (
      <span className="rule-number">
        {input}
        <span className="rule-unit">{text.unit}</span>
      </span>
    );
  }
  // A whole number steps by one between the rule's ends; it can still be typed.
  const current = /^\d+$/.test(value.trim()) ? Number(value.trim()) : null;
  const atMin = current !== null && current <= field.min;
  const atMax = current !== null && current >= field.max;
  const step = (by: number) => {
    if ((by < 0 && atMin) || (by > 0 && atMax)) {
      return;
    }
    const from = current ?? field.min;
    onChange(String(Math.min(field.max, Math.max(field.min, current === null ? from : from + by))));
    setBump((last) => ({ count: last.count + 1, up: by > 0 }));
  };
  return (
    <fieldset className="stepper" aria-describedby={described}>
      <legend className="sr-only">{text.label}</legend>
      <button
        type="button"
        aria-label={t.less}
        aria-disabled={atMin}
        onClick={() => step(-1)}
        onKeyDown={onKey}
      >
        <PathIcon d={ICONS.minus} />
      </button>
      <span className="stepper-window">
        {input}
        <span className="rule-unit">{text.unit}</span>
      </span>
      <button
        type="button"
        aria-label={t.more}
        aria-disabled={atMax}
        onClick={() => step(1)}
        onKeyDown={onKey}
      >
        <PathIcon d={ICONS.plus} />
      </button>
      {/* A step changes the value without moving focus: say the new one. */}
      <output className="sr-only">
        {bump.count > 0 && current !== null ? t.fields[field.rule].say(current) : ""}
      </output>
    </fieldset>
  );
}

/** Beside the rules: what will change, before and after, and the one save that sends it. */
function Pending({
  pending,
  drafts,
  rules,
  saving,
  editing,
  problem,
  signInInstead,
  saved,
  restored,
  onUndo,
  onDiscard,
}: {
  pending: readonly RuleField[];
  drafts: Drafts;
  rules: RulesResponse;
  saving: boolean;
  editing: boolean;
  problem: string | null;
  signInInstead: boolean;
  saved: number | null;
  restored: number;
  onUndo: (rule: RuleName) => void;
  onDiscard: () => void;
}) {
  // Past three changes the list says "y N más" and the rest wait behind that button.
  const [all, setAll] = useState(false);
  const listed = all ? pending : pending.slice(0, PENDING_LISTED);
  // After a save the button pressed is gone: focus goes to what the save answered.
  const done = useRef<HTMLOutputElement>(null);
  useEffect(() => {
    if (saved !== null) {
      done.current?.focus();
    }
  }, [saved]);
  return (
    <section
      id="rules-pending"
      tabIndex={-1}
      className="panel rules-pending"
      aria-labelledby="rules-pending-title"
    >
      <div className="panel-head">
        <h2 id="rules-pending-title">{t.pendingTitle}</h2>
        {pending.length > 0 && (
          <span key={pending.length} className="rules-count">
            {pending.length}
          </span>
        )}
      </div>
      {pending.length > 0 && (
        <>
          <ul className="rules-pending-list">
            {listed.map((field) => (
              <li key={field.rule}>
                <span className="rules-pending-name">{t.fields[field.rule].label}</span>
                <BeforeAfter
                  before={readable(field, shownValue(field, rules))}
                  after={readable(field, drafts[field.rule] ?? "")}
                />
                <button
                  type="button"
                  className="btn quiet icon"
                  aria-label={`${t.undo} ${t.fields[field.rule].label}`}
                  disabled={saving}
                  onClick={() => onUndo(field.rule)}
                >
                  <PathIcon d={ICONS.undo} />
                </button>
              </li>
            ))}
          </ul>
          {pending.length > PENDING_LISTED && (
            <button
              type="button"
              className="btn quiet rules-more"
              aria-expanded={all}
              onClick={() => setAll((current) => !current)}
            >
              {all ? t.fewerChanges : t.moreChanges(pending.length - PENDING_LISTED)}
            </button>
          )}
          {restored > 0 && (
            <p className="notice info">
              <StateShape shape="info" />
              <span>{t.restored(restored)}</span>
            </p>
          )}
          {problem !== null && (
            <p className="notice warn" role="alert">
              <StateShape shape="warn" />
              <span>{problem}</span>
            </p>
          )}
          <div className="rules-pending-actions">
            {signInInstead && (
              <Link to="/ingresar" className="btn">
                {t.signIn}
              </Link>
            )}
            <button type="button" className="btn" disabled={saving} onClick={onDiscard}>
              {t.discard}
            </button>
            <button type="submit" className="btn main" disabled={saving || editing}>
              {saving ? t.saving : t.save}
            </button>
          </div>
          <p className="muted">{t.pendingNote}</p>
        </>
      )}
      {pending.length === 0 && saved !== null && (
        <output ref={done} tabIndex={-1} className="notice ok rules-done">
          <PathIcon d={ICONS.check} className="rule-check" />
          <span>{saved === 0 ? t.savedNothing : t.saved(saved)}</span>
        </output>
      )}
      {pending.length === 0 && saved === null && (
        <p className="rules-pending-empty">
          <PathIcon d={ICONS.pen} />
          <span>{t.pendingEmpty}</span>
        </p>
      )}
    </section>
  );
}

function History({ communityId }: { communityId: string }) {
  const changes = useListRuleChangesCommunitiesCommunityIdRulesChangesGet(communityId);
  // The entries of the first answer; any later one is new on this visit and arrives lit.
  const [first, setFirst] = useState<ReadonlySet<string> | null>(null);
  if (first === null && changes.isSuccess) {
    setFirst(new Set(changes.data.map((row) => row.id)));
  }
  const h = t.history;
  return (
    <section className="panel rules-history" aria-labelledby="rules-history">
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
        <ol className="rules-feed" aria-label={h.caption}>
          {changes.data.map((row) => {
            const field = RULE_FIELDS.find((entry) => entry.rule === row.rule);
            return (
              <li key={row.id} className={first?.has(row.id) === false ? "is-new" : undefined}>
                <strong>{t.fields[row.rule].label}</strong>
                <BeforeAfter
                  before={readable(field, row.previous_value)}
                  after={readable(field, row.new_value)}
                />
                <span className="muted">
                  <time dateTime={row.changed_at}>
                    {CHANGED_ON.format(new Date(row.changed_at))}
                  </time>
                  {" · "}
                  {row.by_platform ? h.byPlatform : h.byCommunity}
                </span>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

/**
 * The rules loading: the real layout, with the real titles, names and hints (known before the
 * data arrives); only the saved values are grey. The first group is open, like the loaded
 * screen's, so the page does not move when the rules arrive.
 */
function RulesSkeleton() {
  return (
    <SkeletonStatus label={t.loading} className="rules-layout">
      <Deck label={t.title} by="tabs" waiting>
        <div className="rules-main deck-group" aria-hidden="true">
          {RULE_COLUMNS.map((column) => (
            <div key={column.map((group) => group.id).join()} className="rules-col deck-group">
              {column.map((group) => (
                <section
                  key={group.id}
                  data-slide={t.groups[group.id]}
                  className={`card rules-group${group.id === "assemblies" ? "" : " is-collapsed"}`}
                >
                  <div className="rules-group-head">
                    <span className="rules-group-icon">
                      <NavIcon name={GROUP_ICONS[group.id]} />
                    </span>
                    <h2>{t.groups[group.id]}</h2>
                    <Skeleton width="96px" height="36px" className="rules-fold" />
                  </div>
                  {group.id === "assemblies" && (
                    <ul className="rules-list">
                      {group.fields.map((field) => (
                        <li key={field.rule}>
                          <div className="rule-row">
                            <div className="rule-text">
                              <span className="rule-name">{t.fields[field.rule].label}</span>
                              <span className="rule-hint">{hintOf(field)}</span>
                            </div>
                            <div className="rule-read">
                              <Skeleton width="72px" height="28px" />
                            </div>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
              ))}
            </div>
          ))}
        </div>
        <div className="rules-aside deck-group" aria-hidden="true">
          <section className="panel" data-slide={t.tabs.pending}>
            <h2>{t.pendingTitle}</h2>
            <Skeleton height="56px" />
          </section>
          <section className="panel" data-slide={t.tabs.history}>
            <h2>{t.history.title}</h2>
            <Skeleton className="skeleton-line" />
            <Skeleton className="skeleton-line" />
          </section>
        </div>
      </Deck>
    </SkeletonStatus>
  );
}
