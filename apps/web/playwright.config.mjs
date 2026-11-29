import { defineConfig } from "@playwright/test";

if (!process.env.E2E_BASE_URL || !process.env.E2E_OUTPUT_DIR)
  throw new Error(
    "E2E_BASE_URL and E2E_OUTPUT_DIR are required; run just test-e2e",
  );

export default defineConfig({
  testDir: "./tests/e2e",
  testMatch: "**/*.e2e.ts",
  outputDir: process.env.E2E_OUTPUT_DIR,
  use: {
    baseURL: process.env.E2E_BASE_URL,
    browserName: "chromium",
    viewport: { width: 360, height: 800 },
  },
});
