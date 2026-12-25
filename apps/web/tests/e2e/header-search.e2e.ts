import { expect, test } from "@playwright/test";

const languages = ["hu", "en", "de"];
const sections = [
  "cikkek",
  "kikotok",
  "hajotipusok",
  "uzemeltetok",
  "zsilipek",
  "szakaszok",
];
test("public page headers keep the banner slot instead of a search form", async ({
  page,
}) => {
  for (const lang of languages) {
    for (const section of [...sections, "duna/hajok"]) {
      await page.goto(`/${lang}/${section}/`);
      const header = page.locator(".site-header");
      await expect(header.getByRole("search")).toHaveCount(0);
      await expect(header.locator(".site-header__banner")).toHaveCount(1);
    }
  }
});

test("public detail headers also render the banner slot without a search form", async ({
  page,
}) => {
  const lists = [
    { list: "/hu/kikotok/?area=duna", item: "#ports-results a" },
    { list: "/hu/hajotipusok/", item: 'main a[href*="/hajotipusok/"]' },
    { list: "/hu/uzemeltetok/", item: 'main a[href*="/uzemeltetok/"]' },
    { list: "/hu/szakaszok/", item: 'main a[href*="/szakaszok/"]' },
    { list: "/hu/zsilipek/", item: 'main a[href*="/zsilipek/"]' },
  ];
  for (const { list, item } of lists) {
    await page.goto(list);
    const link = page.locator(item).first();
    await expect(link).toBeVisible();
    await link.click();
    const header = page.locator(".site-header");
    await expect(header.getByRole("search")).toHaveCount(0);
    await expect(header.locator(".site-header__banner")).toHaveCount(1);
  }
  await page.goto("/hu/hajos/browser-test-vessel/");
  const header = page.locator(".site-header");
  await expect(header.getByRole("search")).toHaveCount(0);
  await expect(header.locator(".site-header__banner")).toHaveCount(1);
});

test("the search page keeps its search form in main and fits a narrow mobile viewport", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 720 });
  for (const lang of languages) {
    await page.goto(`/${lang}/duna/kereses/`);
    const header = page.locator(".site-header");
    await expect(header.getByRole("search")).toHaveCount(0);
    await expect(header.locator(".site-header__banner")).toHaveCount(1);
    const form = page.locator("main").getByRole("search");
    await expect(form).toHaveCount(1);
    await expect(form).toHaveAttribute("action", `/${lang}/duna/kereses/`);
    await expect(form.locator('select[name="area"]')).toHaveCount(0);
    for (const control of await form.locator("input, select, button").all()) {
      const box = await control.boundingBox();
      expect(box).not.toBeNull();
      expect(box!.x).toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width).toBeLessThanOrEqual(320);
    }
  }
});

test("invalid or duplicate waterway cannot redirect", async ({ page }) => {
  for (const query of ["", "area=wrong", "area=duna&area=balaton"]) {
    await page.goto(`/hu/kereses/?${query}`);
    await expect(page.locator("#search-redirect-invalid")).toBeVisible();
    expect(new URL(page.url()).pathname).toBe("/hu/kereses/");
  }
});

test("an invalid waterway can be corrected without losing the search", async ({
  page,
}) => {
  await page.goto("/en/kereses/?area=wrong&q=Vessel+123");
  await expect(page.locator("#search-redirect-invalid")).toBeVisible();
  const form = page.getByRole("search");
  await expect(form.getByRole("searchbox")).toHaveValue("Vessel 123");
  await form.getByRole("button").click();
  await page.waitForURL(/\/en\/duna\/kereses\/\?/);
  expect(new URL(page.url()).searchParams.get("q")).toBe("Vessel 123");
});

test("search retains the query without JavaScript and explains the limitation", async ({
  browser,
  page,
}) => {
  // A JavaScript nelkuli hat navigacio a default idokeret alatt elcsuszhat.
  test.slow();
  await page.goto("/");
  const context = await browser.newContext({
    baseURL: new URL(page.url()).origin,
    javaScriptEnabled: false,
  });
  try {
    const visitor = await context.newPage();
    for (const lang of languages) {
      await visitor.goto(`/${lang}/kereses/`);
      const form = visitor.getByRole("search");
      await form.getByRole("searchbox").fill("87654321");
      await form.getByRole("button").click();
      await visitor.waitForURL(new RegExp(`/${lang}/duna/kereses/\\?`));
      const url = new URL(visitor.url());
      expect(url.searchParams.get("q")).toBe("87654321");
      await expect(visitor.locator("main noscript")).toBeVisible();
      await expect(visitor.locator("main")).toContainText("JavaScript", {
        useInnerText: true,
      });
    }
  } finally {
    await context.close();
  }
});
