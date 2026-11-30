import { existsSync, readdirSync } from "node:fs";
import { defineConfig, mergeConfig } from "vitest/config";
import viteConfig from "./vite.config.ts";

const MINIMUM = { statements: 90, branches: 90, functions: 90, lines: 90 } as const;

// Coverage is measured per feature (and per shared folder), never as a global average,
// so a well-tested feature cannot hide another one that has no tests.
// Git does not keep empty folders, so a checkout has no `src/features` until the first feature
// lands: no features means no per-feature thresholds yet, not a failure.
const featuresDirectory = new URL("src/features", import.meta.url);
const features = existsSync(featuresDirectory)
  ? readdirSync(featuresDirectory, { withFileTypes: true })
      .filter((entry) => entry.isDirectory())
      .map((entry) => `src/features/${entry.name}/**`)
  : [];
const units = [
  ...features,
  "src/api/*.{ts,tsx}",
  "src/auth/**",
  "src/components/**",
  "src/routes/**",
];

export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      environment: "jsdom",
      setupFiles: ["./tests/setup.ts"],
      include: ["src/**/*.test.{ts,tsx}"],
      restoreMocks: true,
      coverage: {
        provider: "v8",
        include: ["src/**/*.{ts,tsx}"],
        exclude: [
          "src/api/generated/**",
          "src/routeTree.gen.ts",
          "src/**/*.test.{ts,tsx}",
          "src/main.tsx",
        ],
        thresholds: { ...MINIMUM, ...Object.fromEntries(units.map((glob) => [glob, MINIMUM])) },
      },
    },
  }),
);
