import type { RulesResponse } from "../../api/generated/model";
import { RULE_FIELDS, isChanged, isWellFormed, type Drafts } from "./rules";

/**
 * The rules a person kept with "Listo" and has not saved yet, remembered per community in the
 * browser's session storage (decided 2026-12-11, design roadmap 3.1): leaving the page, reloading
 * it or losing the session never throws the work away. It holds only rule values, no token and
 * no personal data, and it ends with the tab.
 */
const keyOf = (communityId: string) => `mi-conjunto:rules-drafts:${communityId}`;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/**
 * The drafts stored for this community that still say something: a rule that is no longer
 * different from the saved value (someone else changed it meanwhile), or a value that cannot be
 * sent, is dropped. Storage that is missing, blocked or unreadable is the same as no drafts.
 */
export function loadDrafts(communityId: string, rules: RulesResponse): Drafts {
  let stored: unknown;
  try {
    const raw = window.sessionStorage.getItem(keyOf(communityId));
    stored = raw === null ? null : JSON.parse(raw);
  } catch {
    return {};
  }
  if (!isRecord(stored)) {
    return {};
  }
  const drafts: Drafts = {};
  for (const field of RULE_FIELDS) {
    const draft = stored[field.rule];
    if (typeof draft === "string" && isWellFormed(field, draft) && isChanged(field, draft, rules)) {
      drafts[field.rule] = draft;
    }
  }
  return drafts;
}

/** Remembers the drafts of this community, or forgets them when there are none. */
export function storeDrafts(communityId: string, drafts: Drafts): void {
  try {
    if (Object.keys(drafts).length === 0) {
      window.sessionStorage.removeItem(keyOf(communityId));
    } else {
      window.sessionStorage.setItem(keyOf(communityId), JSON.stringify(drafts));
    }
  } catch {
    // Storage full or blocked: the screen works the same, it only cannot remember.
  }
}

/**
 * Forgets from the stored drafts the values a save has just sent, and only those: a value typed
 * since, even for the same rule, stays. It works on the storage alone, so a save that answers
 * after its form is gone still leaves nothing that looks like unfinished work.
 */
export function forgetDrafts(communityId: string, sent: Drafts): void {
  try {
    const raw = window.sessionStorage.getItem(keyOf(communityId));
    const stored: unknown = raw === null ? null : JSON.parse(raw);
    if (!isRecord(stored)) {
      return;
    }
    const left: Record<string, unknown> = {};
    for (const field of RULE_FIELDS) {
      if (field.rule in stored && stored[field.rule] !== sent[field.rule]) {
        left[field.rule] = stored[field.rule];
      }
    }
    if (Object.keys(left).length === 0) {
      window.sessionStorage.removeItem(keyOf(communityId));
    } else {
      window.sessionStorage.setItem(keyOf(communityId), JSON.stringify(left));
    }
  } catch {
    // Storage blocked or unreadable: nothing was remembered, so nothing is left to forget.
  }
}
