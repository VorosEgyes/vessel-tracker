import { defineConfig } from "@playwright/test";

if (!process.env.PERF_BASE_URL || !process.env.PERF_OUTPUT_DIR)
  throw new Error("Run the browser performance test through just test-perf");

export default defineConfig({
  testDir: "./tests/perf",
  testMatch: "**/*.perf.ts",
  outputDir: process.env.PERF_OUTPUT_DIR,
  workers: 1,
  globalTimeout: 55000,
  use: {
    baseURL: process.env.PERF_BASE_URL,
    browserName: "chromium",
    viewport: { width: 1366, height: 768 },
  },
});
