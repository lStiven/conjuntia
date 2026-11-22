import babel from "@rolldown/plugin-babel";
import { tanstackRouter, tanstackRouterGenerator } from "@tanstack/router-plugin/vite";
import react, { reactCompilerPreset } from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Under Vitest, coverage measures the source as written. Only the route tree is generated:
// no lazy route chunks or route HMR code, and no React Compiler memo-cache branches (their
// "cached" path only runs on a re-render). That injected code is not ours to test.
const underVitest = process.env["VITEST"] !== undefined;

const routerOptions = {
  target: "react",
  autoCodeSplitting: true,
  // Tests live next to the routes they cover; they are not routes.
  routeFileIgnorePattern: String.raw`\.test\.tsx?$`,
} as const;

export default defineConfig({
  plugins: underVitest
    ? [tanstackRouterGenerator(routerOptions), react()]
    : [
        // Must run before React: it generates the route tree and splits route code.
        tanstackRouter(routerOptions),
        react(),
        // React Compiler (stable, through Babel): it memoizes, so no manual useMemo/useCallback.
        babel({ presets: [reactCompilerPreset()] }),
      ],
  server: {
    port: 5173,
    strictPort: true,
    // Same origin in development: the API is reached through /api, so no CORS is needed.
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
