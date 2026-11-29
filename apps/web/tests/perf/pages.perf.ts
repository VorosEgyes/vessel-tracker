import { performance } from "node:perf_hooks";
import { expect, test, type Browser, type Page } from "@playwright/test";

const samples = 30;

async function measure(
  browser: Browser,
  path: string,
  ready: (page: Page) => Promise<void>,
) {
  const timings: number[] = [];
  for (let index = 0; index < samples; index++) {
    const context = await browser.newContext({
      baseURL: process.env.PERF_BASE_URL,
      viewport: { width: 1366, height: 768 },
    });
    try {
      const page = await context.newPage();
      const failures: string[] = [];
      page.on("pageerror", (error) => failures.push(error.message));
      page.on("requestfailed", (request) =>
        failures.push(`${request.url()}: ${request.failure()?.errorText}`),
      );
      page.on("response", (response) => {
        if (
          ["script", "stylesheet"].includes(
            response.request().resourceType(),
          ) &&
          !response.ok()
        ) {
          failures.push(`${response.url()}: ${response.status()}`);
        }
      });
      const start = performance.now();
      const response = await page.goto(path, { waitUntil: "load" });
      expect(response?.status()).toBe(200);
      await ready(page);
      timings.push(performance.now() - start);
      expect(failures).toEqual([]);
    } finally {
      await context.close();
    }
  }
  timings.sort((left, right) => left - right);
  return timings[Math.ceil(samples * 0.95) - 1]!;
}

test("page and search p95 stay below their limits under API load", async ({
  browser,
}) => {
  test.setTimeout(55000);
  const catalog = await measure(browser, "/hu/duna/hajok/", async (page) => {
    await expect(page.locator("#results tr")).toHaveCount(50);
    await expect(
      page.locator("#results .vessel-name a").first(),
    ).toHaveAttribute("href", /catalog_area=duna/);
  });
  const detail = await measure(
    browser,
    "/hu/hajos/perf-vessel-1/",
    async (page) => {
      await expect(page.locator("h1")).toHaveText("PERF VESSEL 1");
    },
  );
  const search = await measure(
    browser,
    "/hu/duna/kereses/?q=PERF%20VESSEL%20299",
    async (page) => {
      await page.waitForFunction(() => {
        const links = document.querySelectorAll("#search-results a");
        return (
          document.querySelectorAll("#search-results tr").length === 1 &&
          links.length === 1 &&
          links[0]?.textContent === "PERF VESSEL 299"
        );
      });
      await expect(page.locator("#search-results a")).toHaveText(
        "PERF VESSEL 299",
      );
    },
  );
  console.log(
    `Browser p95 (${samples} cold loads each): catalogue ${catalog.toFixed(1)} ms, detail ${detail.toFixed(1)} ms, search ${search.toFixed(1)} ms`,
  );
  expect(catalog).toBeLessThan(800);
  expect(detail).toBeLessThan(400);
  expect(search).toBeLessThan(200);
});
