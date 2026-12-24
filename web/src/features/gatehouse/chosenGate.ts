import { useState } from "react";
import type { GateResponse } from "../../api/generated/model";

const keyOf = (communityId: string) => `mi-conjunto.gate:${communityId}`;

function remembered(communityId: string): string | null {
  try {
    return localStorage.getItem(keyOf(communityId));
  } catch {
    return null; // storage blocked: the person is asked
  }
}

/**
 * The gate this device works at (author, 2026-12-23): only its id, per community, kept until
 * someone changes it, because the phone usually stays at its gate. A lone gate needs no
 * question; an id that is no longer in the list is asked again.
 */
export function useChosenGate(
  communityId: string,
  gates: readonly GateResponse[],
): readonly [GateResponse | undefined, (gateId: string) => void] {
  const [chosen, setChosen] = useState(() => remembered(communityId));
  const choose = (gateId: string) => {
    setChosen(gateId);
    try {
      localStorage.setItem(keyOf(communityId), gateId);
    } catch {
      // Not remembered: the choice lasts while this screen is open.
    }
  };
  const lone = gates.length === 1 ? gates[0] : undefined;
  return [gates.find((gate) => gate.id === chosen) ?? lone, choose];
}
