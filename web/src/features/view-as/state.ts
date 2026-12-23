import type { MyStanding } from "../../api/generated/model";
import { VIEWS, type View } from "./views";

const VIEW_KEY = "mc-view-as";
const COMMUNITY_KEY = "mc-view-as:community";

/** The view of this tab. Two tabs of one account can look at two roles side by side. */
export function currentView(): View {
  const stored = window.sessionStorage.getItem(VIEW_KEY);
  return VIEWS.find((view) => view === stored) ?? "real";
}

/** Keeps the view for the tab and says where its screens start. */
export function chooseView(view: View): string {
  window.sessionStorage.setItem(VIEW_KEY, view);
  const community = window.sessionStorage.getItem(COMMUNITY_KEY);
  return view === "guest" || community === null ? "/inicio" : `/c/${community}`;
}

let standing: MyStanding | null = null;
const changes = new EventTarget();

/** What the backend really answered last, before any view reduced it. */
export const realStanding = (): MyStanding | null => standing;

export function rememberStanding(communityId: string, real: MyStanding): void {
  window.sessionStorage.setItem(COMMUNITY_KEY, communityId);
  standing = real;
  changes.dispatchEvent(new Event("change"));
}

export function onStanding(listener: () => void): () => void {
  changes.addEventListener("change", listener);
  return () => {
    changes.removeEventListener("change", listener);
  };
}
