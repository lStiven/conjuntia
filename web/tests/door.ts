import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { vi } from "vitest";
import type {
  MyStanding,
  PackageResponse,
  StaffMovementResponse,
} from "../src/api/generated/model";
import { COMMUNITY_ID, STANDING, communityHandlers } from "./fixtures";
import { renderAt } from "./render";
import { server } from "./server";
import { setAccessToken } from "../src/auth/session";
import { openCamera } from "../src/features/gatehouse/camera";
import { loadReader } from "../src/features/gatehouse/qrReader";

export const BASE = "*/api/communities/:id";
export const GATES = `${BASE}/gates`;
export const UNITS = `${BASE}/gate/units`;
export const RESIDENTS = `${BASE}/units/:unit/residents`;
export const ENTRIES = `${BASE}/gate/entries`;
export const EXITS = `${BASE}/gate/exits`;
export const MOVEMENTS = `${BASE}/gates/:gate/movements`;
export const BY_DOCUMENT = `${BASE}/gate/movements/by-document`;
export const PACKAGES = `${BASE}/gate/packages`;
export const DELIVER = `${PACKAGES}/:package/deliver`;
export const ERASE = `${BASE}/visitors/:visitor/erase`;

export const id = (tail: string) => `00000000-0000-4000-8000-${tail.padStart(12, "0")}`;
export const GUARD: MyStanding = { ...STANDING, permissions: ["gatehouse.operate"] };
export const MANAGER: MyStanding = {
  ...STANDING,
  permissions: ["units.manage", "gatehouse.operate"],
};
export const MAIN = { id: id("d1"), name: "Portería principal" };
export const CARS = { id: id("d2"), name: "Portería vehicular" };
export const HOME = { id: id("b1"), tower: "2", number: "504" };
export const ALL_UNITS = [
  { id: id("b0"), tower: "1", number: "101" },
  HOME,
  { id: id("b2"), tower: "2", number: "1201" },
];
export const LAURA = { person_id: id("a1"), full_name: "Laura Gómez", can_authorise: true };
export const CAMILA = { person_id: id("a2"), full_name: "Camila Ruiz", can_authorise: false };
export const TOKEN = "a-visitor-code";
export const REMEMBERED = `mi-conjunto.gate:${COMMUNITY_ID}`;

export const movement = (part: Partial<StaffMovementResponse> = {}): StaffMovementResponse => ({
  event_id: id("e1"),
  gate_id: MAIN.id,
  gate_name: MAIN.name,
  unit_id: HOME.id,
  kind: "entry",
  via: "qr",
  occurred_at: "2026-12-23T23:31:00Z",
  visitor_ref: null,
  ...part,
});

export const parcel = (part: Partial<PackageResponse> = {}): PackageResponse => ({
  id: id("f1"),
  unit_id: HOME.id,
  gate_id: MAIN.id,
  description: "Caja mediana",
  received_at: "2026-12-01T20:20:00Z",
  delivered_at: null,
  delivered_to: null,
  ...part,
});

type Sent = "entry" | "exit" | "search" | "receive" | `deliver ${string}` | `erase ${string}`;

/** The door, or another gate screen, with its backend; `sent` keeps every body it received. */
export function open({
  standing = GUARD,
  gates = [MAIN],
  movements = [] as StaffMovementResponse[],
  packages = [] as PackageResponse[],
  at = "porteria",
} = {}) {
  let waiting = [...packages];
  setAccessToken("token-1");
  const sent: { to: Sent; body: unknown }[] = [];
  const asked: string[] = [];
  server.use(
    ...communityHandlers(standing),
    http.get(GATES, () => HttpResponse.json(gates)),
    http.get(UNITS, () => HttpResponse.json(ALL_UNITS)),
    http.get(RESIDENTS, () => HttpResponse.json([LAURA, CAMILA])),
    http.get(MOVEMENTS, ({ request }) => {
      asked.push(request.url);
      return HttpResponse.json(movements);
    }),
    http.post(ENTRIES, async ({ request }) => {
      sent.push({ to: "entry", body: await request.json() });
      return HttpResponse.json({ tower: "2", number: "504", visitor_name: "María Torres" });
    }),
    http.post(EXITS, async ({ request }) => {
      sent.push({ to: "exit", body: await request.json() });
      return HttpResponse.json({ tower: "2", number: "504" });
    }),
    http.post(BY_DOCUMENT, async ({ request }) => {
      sent.push({ to: "search", body: await request.json() });
      return HttpResponse.json(movements);
    }),
    http.get(PACKAGES, () => HttpResponse.json(waiting)),
    http.post<never, { unit_id: string; description: string }>(PACKAGES, async ({ request }) => {
      const body = await request.json();
      sent.push({ to: "receive", body });
      const entry = parcel({ ...body, id: id("f9"), received_at: new Date().toISOString() });
      waiting.push(entry);
      return HttpResponse.json(entry, { status: 201 });
    }),
    http.post<{ package: string }>(DELIVER, async ({ request, params }) => {
      sent.push({ to: `deliver ${params.package}`, body: await request.json() });
      waiting = waiting.filter((entry) => entry.id !== params.package);
      return HttpResponse.json(parcel({ id: params.package }));
    }),
    http.post<{ visitor: string }>(ERASE, ({ params }) => {
      sent.push({ to: `erase ${params.visitor}`, body: null });
      return HttpResponse.json({ visitor_id: params.visitor, erased_at: "2026-12-24T00:00:00Z" });
    }),
  );
  const { router } = renderAt(`/c/${COMMUNITY_ID}/${at}`);
  return { sent, asked, router, user: userEvent.setup() };
}

/** Answers `url` with an error; without a status, the server is not reached. */
export function refuse(
  method: "get" | "post",
  url: string,
  status?: number,
  detail: unknown = "English",
) {
  server.use(
    http[method](url, () =>
      status === undefined ? HttpResponse.error() : HttpResponse.json({ detail }, { status }),
    ),
    http.post("*/api/identity/refresh", () => HttpResponse.json({ detail: "x" }, { status: 401 })),
  );
}

export const button = (name: string | RegExp) => screen.findByRole("button", { name });
export const heading = (name: string | RegExp) => screen.findByRole("heading", { level: 1, name });
export const alert = () => screen.findByRole("alert");

// oxlint-disable-next-line typescript/no-unsafe-type-assertion -- jsdom has no MediaStream; the screen only hands it to the video.
export const STREAM = {} as MediaStream;
export const stop = vi.fn<() => void>();
export const torch = vi.fn<(on: boolean) => Promise<void>>();

/** A camera that opens and a reader that finds `TOKEN`. Call it in `beforeEach`; the test file
 * mocks both modules (`vi.mock` is hoisted per file). */
export function workingCamera(): void {
  stop.mockReset();
  torch.mockReset().mockResolvedValue(undefined);
  vi.mocked(openCamera).mockResolvedValue({ stream: STREAM, torch: null, stop });
  vi.mocked(loadReader).mockResolvedValue(() => TOKEN);
}

export type User = ReturnType<typeof userEvent.setup>;

export async function scan(user: User, way: "Entrada" | "Salida" = "Entrada") {
  await user.click(await screen.findByRole("radio", { name: way }));
  await user.click(await button(/Escanear código/));
}

export async function pickUnit(user: User) {
  await user.click(await screen.findByRole("radio", { name: "2" }));
  await user.click(await button("504"));
}
