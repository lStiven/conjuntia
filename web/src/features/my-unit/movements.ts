import type { MovementResponse } from "../../api/generated/model";
import { bogotaDay } from "../people";
import { texts } from "./texts";

const t = texts.packages.log;
const HOW: Readonly<Record<string, string>> = t.how;

/** What a line of the gate log says, in the resident's words. */
export function describeMovement(movement: MovementResponse): {
  readonly title: string;
  readonly detail: string;
} {
  const { kind, via, gate_name: gate } = movement;
  if (kind === "package") {
    return { title: t.arrived, detail: gate };
  }
  if (kind === "handover") {
    return { title: t.handedOver, detail: gate };
  }
  const verb = kind === "exit" ? t.left : t.entered;
  if (via === "household") {
    return { title: t.person(verb), detail: gate };
  }
  const how = HOW[via];
  return { title: t.visitor(verb), detail: how === undefined ? gate : `${how}, ${gate}` };
}

/** The log by calendar day in Bogotá, keeping the order it came in (newest first). */
export function byDay(
  movements: readonly MovementResponse[],
): { readonly day: string; readonly entries: readonly MovementResponse[] }[] {
  const groups = Map.groupBy(movements, (entry) => bogotaDay(new Date(entry.occurred_at)));
  return [...groups].map(([day, entries]) => ({ day, entries }));
}
