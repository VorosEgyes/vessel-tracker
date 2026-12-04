import { expect, test } from "@playwright/test";

test("search can retry a failed query without changing the address", async ({
  page,
}) => {
  let fail = true;
  await page.route(/\/api\/v1\/search\?/, (route) =>
    fail ? route.fulfill({ status: 503 }) : route.continue(),
  );
  await page.goto("/en/duna/kereses/?q=87654321");
  await expect(page.locator("#search-retry")).toBeVisible();
  await expect(page.locator("#search-empty-actions")).toBeHidden();
  fail = false;
  await page.locator("#search-retry").click();
  await expect(page.locator("#search-results")).toContainText("DUNA TEST");
  await expect(page.locator("#search-retry")).toBeHidden();
  await expect(page).toHaveURL(/q=87654321/);
});

test("port list retries a failed filtered request but not invalid input", async ({
  page,
}) => {
  let fail = true;
  await page.route(/\/api\/v1\/ports\?/, (route) =>
    fail ? route.fulfill({ status: 503 }) : route.continue(),
  );
  await page.goto("/hu/kikotok/?area=duna&country_code=HU");
  await expect(page.locator("#ports-retry")).toBeVisible();
  fail = false;
  await page.locator("#ports-retry").click();
  await expect(page.locator("#ports-results")).toContainText("BROWSER-PORT-1");
  await expect(page.locator("#ports-retry")).toBeHidden();
  await expect(page).toHaveURL(/country_code=HU/);
  await page.goto("/hu/kikotok/?area=duna&country_code=HUN");
  await expect(page.locator("#ports-feedback")).toContainText("kétbetűs");
  await expect(page.locator("#ports-retry")).toBeHidden();
});

test("port list discards a partial rendering before retrying", async ({
  page,
}) => {
  let malformed = true;
  await page.route(/\/api\/v1\/ports\?/, async (route) => {
    if (!malformed) return route.continue();
    const response = await route.fetch();
    const body = await response.json();
    body.data.push({ ...body.data[0], name: null });
    await route.fulfill({ response, json: body });
  });
  await page.goto("/hu/kikotok/?area=duna");
  await expect(page.locator("#ports-retry")).toBeVisible();
  await expect(page.locator("#ports-results li")).toHaveCount(0);
  malformed = false;
  await page.locator("#ports-retry").click();
  await expect(page.locator("#ports-results")).toContainText("BROWSER-PORT-1");
  await expect(page.locator("#ports-retry")).toBeHidden();
});

test("catalogue retries its current filters and does not retry a rejected request", async ({
  page,
}) => {
  let fail = true;
  await page.route(/\/api\/v1\/vessels\?/, (route) =>
    fail ? route.fulfill({ status: 503 }) : route.continue(),
  );
  await page.goto("/hu/duna/hajok/?q=87654321");
  await expect(page.locator("#catalog-retry")).toBeVisible();
  fail = false;
  await page.locator("#catalog-retry").click();
  await expect(page.locator("#results")).toContainText("DUNA TEST");
  await expect(page.locator("#catalog-retry")).toBeHidden();
  await expect(page).toHaveURL(/q=87654321/);
  // **A 4xx NEM UJITHATO** (a hibas keres -> egy uj proba ugyanazt
  // adja) -> **a feedback lathato, a retry gomb rejtve** ->
  // **az 5xx ujithato** (a fenti eset).
  await page.route(/\/api\/v1\/vessels\?/, (route) =>
    route.fulfill({ status: 422, json: { detail: "nem tamogatott szurok" } }),
  );
  await page.goto("/hu/duna/hajok/?q=87654321");
  await expect(page.locator("#feedback")).toBeVisible();
  await expect(page.locator("#catalog-retry")).toBeHidden();
});

test("article list and detail independently retry failures, not missing articles", async ({
  page,
}) => {
  let fail = true;
  await page.route(/\/api\/v1\/articles?\?/, (route) =>
    fail ? route.fulfill({ status: 503 }) : route.continue(),
  );
  await page.goto("/en/cikkek/?category=e2e-news");
  await expect(page.locator("#articles-retry")).toBeVisible();
  fail = false;
  await page.locator("#articles-retry").click();
  await expect(page.locator("#articles-results")).toContainText(
    "Browser article",
  );
  await expect(page).toHaveURL(/category=e2e-news/);
  fail = true;
  await page.getByRole("link", { name: "Browser article" }).click();
  await expect(page.locator("#articles-retry")).toBeVisible();
  fail = false;
  await page.locator("#articles-retry").click();
  await expect(page.locator("#article-title")).toHaveText("Browser article");
  await expect(page.locator("#articles-retry")).toBeHidden();
  await page.goto("/en/cikkek/?slug=missing-article");
  await expect(page.locator("#articles-status")).toContainText("no longer");
  await expect(page.locator("#articles-retry")).toBeHidden();
});
