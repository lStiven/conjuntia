import { setupServer } from "msw/node";

/**
 * The API as the tests see it. Handlers are added per test and may only simulate
 * endpoints present in ../openapi.json (see web/CLAUDE.md).
 */
export const server = setupServer();
