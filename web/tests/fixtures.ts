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
  read_only: false,
  permissions: [],
  relations: [],
  temporary_pass_days: 1,
};

/** A community's rules as `GET /communities/{id}/rules` answers them. */
export const RULES = {
  unit_with_outstanding_items_may_vote: false,
  max_proxies_per_person: 2,
  min_notice_days: 15,
  temporary_pass_days: 1,
  tenant_may_enter_lottery: false,
  max_people_per_tenant: 4,
  max_tenants_per_unit: 2,
  lottery_frequency: "yearly",
  coefficient_tolerance: "0.050",
  max_active_visitor_qr_per_unit: 10,
  max_active_passes_per_unit: 3,
  outstanding_items_deadline_days: 1,
  assembly_entry_limit_minutes: 0,
} as const;

/** A unit as `GET /communities/{id}/units` lists it. */
export function unitBody(tower: string, number: string, coefficient: string) {
  return {
    id: `00000000-0000-4000-8000-${(tower + number).padStart(12, "0")}`,
    tower,
    number,
    coefficient,
    created_at: "2026-01-01T00:00:00Z",
  };
}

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
