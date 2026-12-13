import { defineConfig } from "orval";

// The typed client is generated from the backend's contract (`just openapi`): one file per
// OpenAPI tag with its fetch functions and TanStack Query hooks, plus one file per schema.
// Every request goes through `apiFetch` (src/api/client.ts): base URL and session token.
// `just check-changed` generates the client of two versions of the contract in a scratch
// folder to see which generated files a contract change touches (scripts/check-changed.sh);
// ORVAL_INPUT and ORVAL_OUTPUT exist only for that, everything else uses the defaults.
const input = process.env["ORVAL_INPUT"] ?? "../openapi.json";
const output = process.env["ORVAL_OUTPUT"] ?? "src/api/generated";

export default defineConfig({
  api: {
    input: { target: input },
    output: {
      target: `${output}/endpoints.ts`,
      schemas: `${output}/model`,
      mode: "tags-split",
      client: "react-query",
      httpClient: "fetch",
      clean: true,
      // Path parameters come from the browser URL: encode them so an id such as
      // "A/../B" can never point the request (and its query key) at another resource.
      urlEncodeParameters: true,
      override: {
        mutator: { path: "src/api/client.ts", name: "apiFetch" },
        // A 2xx resolves to its body; any other status throws ApiError (see apiFetch).
        fetch: { includeHttpResponseReturnType: false },
      },
    },
  },
});
