import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";

/**
 * The API as the tests see it. Handlers are added per test and may only simulate
 * endpoints present in ../openapi.json (see web/CLAUDE.md).
 *
 * The one default: the person's communities, which every community shell asks for to fill its
 * switcher. It is empty, so a person lands on the picker; a test that cares overrides it.
 */
export const server = setupServer(
  http.get("*/api/me/communities", () => HttpResponse.json({ communities: [] })),
);
