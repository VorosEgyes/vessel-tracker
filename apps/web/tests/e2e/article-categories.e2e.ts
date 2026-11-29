import { expect, test } from "@playwright/test";

test("category navigation pages and retains the chosen category across languages", async ({
  page,
}) => {
  await page.route(/\/api\/v1\/article-categories\?/, async (route) => {
    const url = new URL(route.request().url());
    const requestedPage = Number(url.searchParams.get("page"));
    url.searchParams.set("page", "1");
    const response = await route.fetch({ url: url.toString() });
    const payload = await response.json();
    payload.meta.page = requestedPage;
    payload.meta.has_more = requestedPage === 1;
    if (requestedPage === 1) {
      payload.data[0].code = "other";
      payload.data[0].name = "Other category";
    }
    await route.fulfill({ response, json: payload });
  });
  await page.goto("/en/cikkek/");
  await expect(page.locator("#article-categories-list")).toContainText(
    "Other category",
  );
  await page.locator("#article-categories-next").click();
  await expect(page.locator("#article-categories-page")).toHaveText("Page 2");
  await page.locator("#article-categories-list").getByRole("link").click();
  await expect(page).toHaveURL(/category=e2e-news/);
  await expect(page.locator("#articles-results")).toContainText(
    "Browser article",
  );
  await page.locator("nav.languages").getByRole("link", { name: "DE" }).click();
  await expect(page).toHaveURL(/\/de\/cikkek\/\?category=e2e-news$/);
  await expect(page.locator("#article-category-filter")).toBeVisible();
  await expect(page.locator("#article-categories-list")).toContainText(
    "Other category",
  );
});

test("category loading errors can be retried without hiding articles", async ({
  page,
}) => {
  let fail = true;
  await page.route(/\/api\/v1\/article-categories\?/, async (route) => {
    if (fail) await route.fulfill({ status: 503, body: "unavailable" });
    else await route.continue();
  });
  await page.goto("/en/cikkek/");
  await expect(page.locator("#article-categories-status")).toHaveText(
    "Categories are unavailable.",
  );
  await expect(page.locator("#articles-results")).toContainText(
    "Browser article",
  );
  fail = false;
  await page.locator("#article-categories-retry").click();
  await expect(page.locator("#article-categories-list")).toContainText(
    "Browser category",
  );
});
