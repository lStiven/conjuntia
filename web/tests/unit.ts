import { http, HttpResponse } from "msw";
import type {
  MovementResponse,
  MyStanding,
  PackageResponse,
  PassResponse,
  QrResponse,
  RelationKind,
  UnitPersonResponse,
} from "../src/api/generated/model";
import { PERSON_ID, STANDING, communityHandlers } from "./fixtures";
import { server } from "./server";

export const UNIT_ID = "00000000-0000-4000-8000-0000000000b1";
export const OTHER_UNIT_ID = "00000000-0000-4000-8000-0000000000b2";
export const UNIT_API = "*/api/communities/:id/units/:unit";
export const TOKEN = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789-_AbCdE";
export const DIGITS = "482913";
const PARTNER_ID = "00000000-0000-4000-8000-0000000000a2";
const NOW = new Date();

/** An instant some days from now, at noon in Bogotá, so it never crosses midnight. */
export function daysFromNow(days: number): string {
  const day = new Date(NOW.getTime() + days * 86_400_000);
  return `${dayInBogota(day)}T17:00:00Z`;
}

function dayInBogota(date: Date): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Bogota" }).format(date);
}

/** The calendar day some days from today in Bogotá. */
export const dayFromNow = (days: number) => daysFromNow(days).slice(0, 10);

/** The local midnight that ends a day `days` from today, as the backend stores an end. */
export const endOfDay = (days: number) => `${dayFromNow(days + 1)}T05:00:00Z`;

export function standingAs(kind: RelationKind, also: MyStanding["relations"] = []): MyStanding {
  return {
    ...STANDING,
    temporary_pass_days: 2,
    relations: [{ unit_id: UNIT_ID, tower: "2", number: "504", kind }, ...also],
  };
}

export function personIn(
  over: Partial<UnitPersonResponse> & Pick<UnitPersonResponse, "id" | "kind" | "full_name">,
): UnitPersonResponse {
  return {
    person_id: over.id,
    unit_id: UNIT_ID,
    slot: 1,
    sponsor_person_id: null,
    valid_from: "2021-03-12T17:00:00Z",
    valid_until: null,
    not_renewing: false,
    is_minor: false,
    has_account: true,
    ...over,
  };
}

export const ME_OWNER = personIn({
  id: "r-me",
  person_id: PERSON_ID,
  kind: "owner",
  full_name: "Laura Gómez",
});
export const PARTNER = personIn({
  id: "r-partner",
  person_id: PARTNER_ID,
  kind: "owner",
  full_name: "Andrés Ruiz",
});
export const CHILD = personIn({
  id: "r-child",
  kind: "household",
  full_name: "Martín Gómez",
  sponsor_person_id: PERSON_ID,
});
export const TENANT = personIn({
  id: "r-tenant",
  kind: "tenant",
  full_name: "Camilo Ortiz",
  valid_from: daysFromNow(-100),
  valid_until: endOfDay(200),
});

export function qrCode(over: Partial<QrResponse> = {}): QrResponse {
  return {
    id: "q-1",
    unit_id: UNIT_ID,
    visitor_id: "v-1",
    visitor_name: "María Torres",
    valid_on: dayFromNow(0),
    status: "active",
    issued_at: daysFromNow(0),
    voided_at: null,
    entered_at: null,
    token: TOKEN,
    short_code: DIGITS,
    ...over,
  };
}

export function tempPass(over: Partial<PassResponse> = {}): PassResponse {
  return {
    id: "p-1",
    unit_id: UNIT_ID,
    visitor_id: "v-2",
    visitor_name: "Juan Ramírez",
    valid_from: `${dayFromNow(0)}T05:00:00Z`,
    valid_until: endOfDay(1),
    days: 2,
    status: "active",
    issued_at: daysFromNow(-1),
    voided_at: null,
    token: TOKEN,
    short_code: DIGITS,
    ...over,
  };
}

export function parcel(over: Partial<PackageResponse> = {}): PackageResponse {
  return {
    id: "k-1",
    unit_id: UNIT_ID,
    gate_id: "g-1",
    description: "Caja mediana",
    received_at: daysFromNow(0),
    delivered_at: null,
    delivered_to: null,
    ...over,
  };
}

export function movement(over: Partial<MovementResponse> = {}): MovementResponse {
  return {
    event_id: "e-1",
    gate_id: "g-1",
    gate_name: "Portería principal",
    unit_id: UNIT_ID,
    kind: "entry",
    via: "qr",
    occurred_at: daysFromNow(0),
    ...over,
  };
}

export interface UnitData {
  readonly standing?: MyStanding;
  readonly people?: readonly UnitPersonResponse[];
  readonly items?: readonly { readonly kind: string; readonly incurred_on: string }[];
  readonly qrs?: readonly QrResponse[];
  readonly passes?: readonly PassResponse[];
  readonly packages?: readonly PackageResponse[];
  readonly movements?: readonly MovementResponse[];
}

/** The API of one resident's unit. Arrays are read on each request, so a test may change them. */
export function serveUnit(data: UnitData = {}): void {
  const items = data.items ?? [];
  server.use(
    ...communityHandlers(data.standing ?? standingAs("owner")),
    http.get("*/api/communities/:id/account-status/units/:unit/standing", () =>
      HttpResponse.json({
        unit_id: UNIT_ID,
        in_good_standing: items.length === 0,
        open_items: items,
      }),
    ),
    http.get(`${UNIT_API}/relations`, () => HttpResponse.json(data.people ?? [ME_OWNER])),
    http.get(`${UNIT_API}/visitor-qrs`, () => HttpResponse.json(data.qrs ?? [])),
    http.get(`${UNIT_API}/passes`, () => HttpResponse.json(data.passes ?? [])),
    http.get(`${UNIT_API}/packages`, () => HttpResponse.json(data.packages ?? [])),
    http.get(`${UNIT_API}/movements`, () => HttpResponse.json(data.movements ?? [])),
  );
}

/** An endpoint that refuses with a status and an English text no screen may show. */
export function refuse(method: "get" | "post", path: string, status: number): void {
  server.use(
    http[method](`${UNIT_API}/${path}`, () =>
      HttpResponse.json({ detail: "backend words" }, { status }),
    ),
  );
}
