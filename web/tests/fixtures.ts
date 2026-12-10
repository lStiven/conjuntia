import { http, HttpResponse } from "msw";
import type { MyStanding } from "../src/api/generated/model";

export const COMMUNITY_ID = "00000000-0000-4000-8000-0000000000c1";
export const OTHER_COMMUNITY_ID = "00000000-0000-4000-8000-0000000000c2";
export const PERSON_ID = "00000000-0000-4000-8000-0000000000a1";

export const ME = {
  id: "00000000-0000-4000-8000-000000000001",
  email: "marta.rojas@correo.com",
  full_name: "Marta Rojas Díaz",
  is_platform_administrator: false,
};

export const STANDING: MyStanding = {
  person_id: PERSON_ID,
  is_platform_administrator: false,
  permissions: [],
  relations: [],
};

export function communityBody(id = COMMUNITY_ID, name = "Torres del Parque") {
  return {
    id,
    name,
    nit: "900123456-8",
    city: "Bogotá",
    address: "Calle 1 # 2-3",
    created_at: "2026-01-01T00:00:00Z",
  };
}

/** Handlers for a signed-in person inside one community. */
export function communityHandlers(standing: MyStanding = STANDING) {
  return [
    http.get("*/api/identity/me", () => HttpResponse.json(ME)),
    http.get("*/api/communities/:id", () => HttpResponse.json(communityBody())),
    http.get("*/api/communities/:id/me", () => HttpResponse.json(standing)),
  ];
}
