import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

/** A vissza-linket a `vessel-navigation.ts` dusitja (a szurok visszaallitasahoz
 * kell a `?catalog_query=...`) -> **a link a statikus HTML-ben query nelkul
 * mutat a katalogusba** -> **ha a kattintas a dusitas ELOTT tortenik, a
 * szurok elvesznek** -> **a teszt megvarja a dusitott href-et** (a `?` a
 * jelzoje). */
async function clickBackToCatalog(page: Page) {
  const link = page.getByRole("link", { name: /Vissza a katalógushoz/ });
  await expect(link).toHaveAttribute("href", /\?/);
  await link.click();
}

test("lock lists and return links work in all languages without JavaScript", async ({
  browser,
  page,
}) => {
  await page.goto("/");
  const context = await browser.newContext({
    baseURL: new URL(page.url()).origin,
    javaScriptEnabled: false,
  });
  try {
    const visitor = await context.newPage();
    for (const [lang, title] of [
      ["hu", "Zsilipek"],
      ["en", "Locks"],
      ["de", "Schleusen"],
    ]) {
      await visitor.goto(`/${lang}/zsilipek/`);
      await expect(visitor.locator("h1")).toHaveText(title);
      await expect(visitor.locator('meta[name="robots"]')).toHaveAttribute(
        "content",
        "noindex",
      );
      const link = visitor
        .locator("#lock-list")
        .getByRole("link", { name: "Böngészős zsilip" });
      await expect(link).toHaveAttribute("href", /^\/hu\/zsilipek\/z-\d+\/$/);
      await link.click();
      await expect(visitor.locator("h1")).toHaveText("Böngészős zsilip");
      await visitor.getByRole("link", { name: "Vissza a zsilipekhez" }).click();
      await expect(visitor).toHaveURL(/\/hu\/zsilipek\/$/);
    }
  } finally {
    await context.close();
  }
});

test("language choice persists without overriding explicit URLs", async ({
  page,
  context,
}) => {
  await page.goto("/hu/duna/hajok/");
  await page
    .locator("nav.languages")
    .getByRole("link", { name: "EN" })
    .dispatchEvent("auxclick", { button: 2, bubbles: true });
  expect(
    (await context.cookies()).find((item) => item.name === "site_lang"),
  ).toBeUndefined();
  await page.locator("nav.languages").getByRole("link", { name: "DE" }).click();
  await expect(page).toHaveURL(/\/de\/duna\/hajok/);
  const cookie = (await context.cookies()).find(
    (item) => item.name === "site_lang",
  );
  expect(cookie?.value).toBe("de");
  expect(cookie?.sameSite).toBe("Lax");
  expect(cookie!.expires - Date.now() / 1000).toBeGreaterThan(364 * 86400);
  await page.goto("/en/duna/hajok/");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  expect(
    (await context.cookies()).find((item) => item.name === "site_lang")?.value,
  ).toBe("de");
  await page.goto("/");
  await expect(page.locator("#language-preference")).toHaveText(
    "Empfohlene Sprache: Deutsch",
  );
  await expect(
    page.locator("[data-language-choices] li").first(),
  ).toHaveAttribute("data-language", "de");
  await page
    .locator('[data-language="en"]')
    .getByRole("link", { name: /English/ })
    .click();
  await page.goBack();
  await expect(page.locator("#language-preference")).toHaveText(
    "Suggested language: English",
  );
});

test("the landing page suggests the browser language only without a saved choice", async ({
  browser,
  page,
}) => {
  await page.goto("/");
  const baseURL = new URL(page.url()).origin;
  const context = await browser.newContext({ baseURL, locale: "en-US" });
  try {
    await context.addCookies([
      { name: "site_lang", value: "invalid", url: baseURL },
    ]);
    const visitor = await context.newPage();
    await visitor.goto("/");
    await expect(visitor.locator("#language-preference")).toHaveText(
      "Suggested language: English",
    );
    await expect(
      visitor.locator("[data-language-choices] li").first(),
    ).toHaveAttribute("data-language", "en");
  } finally {
    await context.close();
  }
});

test("language navigation remains usable without JavaScript", async ({
  browser,
  page,
}) => {
  await page.goto("/");
  const baseURL = new URL(page.url()).origin;
  const context = await browser.newContext({
    baseURL,
    javaScriptEnabled: false,
  });
  try {
    const visitor = await context.newPage();
    await visitor.goto("/");
    await expect(visitor.locator("#language-preference")).toBeHidden();
    await visitor
      .locator('[data-language="de"]')
      .getByRole("link", { name: /Deutsch/ })
      .click();
    await expect(visitor).toHaveURL(/\/de\/duna\/hajok/);
    await visitor
      .locator("nav.languages")
      .getByRole("link", { name: "HU" })
      .click();
    await expect(visitor).toHaveURL(/\/hu\/duna\/hajok/);
  } finally {
    await context.close();
  }
});

test("published articles use live localized content and safe Markdown", async ({
  page,
}) => {
  await page.goto("/hu/duna/hajok/");
  await page.getByRole("link", { name: "Cikkek", exact: true }).click();
  await expect(page.locator("#articles-results")).toContainText(
    "Browser article",
  );
  await expect(page.locator("#articles-results")).toContainText(
    "Más nyelven: EN",
  );
  await expect(page.locator("#articles-results")).not.toContainText(
    "Private draft",
  );
  await expect(page.locator("#articles-results span[lang=en]")).toHaveText(
    "Browser category",
  );
  await expect(page.locator("#articles-results")).not.toContainText(
    "Private category",
  );
  await page.getByRole("link", { name: "Browser article" }).click();
  await expect(page.locator("#article-title")).toHaveText("Browser article");
  await expect(page.locator("#article-title")).toHaveAttribute("lang", "en");
  await expect(page.locator("#article-meta span[lang=en]")).toHaveText(
    "Browser category",
  );
  await expect(page.locator("#article-meta")).toContainText("Más nyelven: EN");
  await expect(page.locator("#article-body h1")).toHaveText("Safe heading");
  await expect(page.locator("#article-body strong")).toHaveText("Bold content");
  await expect(page.locator("#article-body img")).toHaveCount(0);
  await expect(
    page.locator("#article-body a[href^='javascript:']"),
  ).toHaveCount(0);
  await expect(page.locator("#article-translation")).toContainText(
    "Más nyelven: EN",
  );
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute(
    "content",
    "noindex",
  );
  await page.route(/\/api\/v1\/article\?/, (route) =>
    route.fulfill({ status: 404, body: "not found" }),
  );
  await page.reload();
  await expect(page.locator("#articles-status")).toContainText(
    "már nem érhető el",
  );
  await expect(page.locator("#article-detail")).toBeHidden();
  await expect(page.locator("#article-body")).toBeEmpty();
});

test("article list distinguishes errors and invalid pages from an empty list", async ({
  page,
}) => {
  await page.goto("/en/cikkek/?page=99");
  await expect(page.locator("#articles-status")).toContainText("No articles");
  await page.goto("/en/cikkek/?page=invalid");
  await expect(page.locator("#articles-status")).toContainText("unavailable");
  await page.route(/\/api\/v1\/articles\?/, (route) =>
    route.fulfill({ status: 503, body: "unavailable" }),
  );
  await page.goto("/en/cikkek/");
  await expect(page.locator("#articles-status")).toContainText("unavailable");
});

test("returning from an article preserves the list page across languages", async ({
  page,
}) => {
  await page.route(/\/api\/v1\/articles\?/, async (route) => {
    const url = new URL(route.request().url());
    if (url.searchParams.get("page") === "2") {
      url.searchParams.set("page", "1");
      const response = await route.fetch({ url: url.toString() });
      const payload = await response.json();
      payload.meta.page = 2;
      await route.fulfill({ response, json: payload });
    } else {
      await route.continue();
    }
  });
  await page.goto("/en/cikkek/?page=2");
  await page.getByRole("link", { name: "Browser article" }).click();
  await expect(page.locator("#article-title")).toHaveText("Browser article");
  await page.locator("nav.languages").getByRole("link", { name: "DE" }).click();
  await expect(page.locator("#article-title")).toHaveText("Browser article");
  await page.locator("#article-back").click();
  await expect(page).toHaveURL(/\/de\/cikkek\/\?page=2$/);
  await expect(page.locator("#articles-page")).toHaveText("Seite 2");
  await expect(page.locator("#articles-results")).toContainText(
    "Browser article",
  );
  await page.goto("/en/cikkek/?slug=..%2Fbrowser-article&page=invalid");
  await expect(page.locator("#article-title")).toHaveText("Browser article");
  await page.locator("#article-back").click();
  await expect(page).toHaveURL(/\/en\/cikkek\/$/);
});

test("article categories filter the list and survive detail and language navigation", async ({
  page,
}) => {
  await page.goto("/en/cikkek/");
  await page
    .locator("#articles-results")
    .getByRole("link", { name: "Browser category" })
    .click();
  await expect(page).toHaveURL(/\/en\/cikkek\/\?category=e2e-news$/);
  await expect(page.locator("#article-category-filter")).toContainText(
    "Category filter active.",
  );
  await page.getByRole("link", { name: "Browser article" }).click();
  await expect(page.locator("#article-title")).toHaveText("Browser article");
  await page.locator("nav.languages").getByRole("link", { name: "DE" }).click();
  await expect(page.locator("#article-title")).toHaveText("Browser article");
  await page.locator("#article-back").click();
  await expect(page).toHaveURL(/\/de\/cikkek\/\?category=e2e-news$/);
  await expect(page.locator("#articles-results")).toContainText(
    "Browser article",
  );
  await page
    .locator("#article-category-filter")
    .getByRole("link", { name: "Alle Artikel" })
    .click();
  await expect(page).toHaveURL(/\/de\/cikkek\/$/);
  await expect(page.locator("#article-category-filter")).toBeHidden();
  await page.goto("/en/cikkek/?category=no-such-category");
  await expect(page.locator("#articles-status")).toContainText("No articles");
  await expect(page.locator("#article-category-filter")).toBeVisible();
});

test("category and page context survive pagination and special characters", async ({
  page,
}) => {
  const category = "news & other";
  await page.route(/\/api\/v1\/articles\?/, async (route) => {
    const url = new URL(route.request().url());
    const requestedCategory = url.searchParams.get("category");
    const requestedPage = Number(url.searchParams.get("page"));
    if (requestedCategory !== null) expect(requestedCategory).toBe(category);
    url.searchParams.delete("category");
    url.searchParams.set("page", "1");
    const response = await route.fetch({ url: url.toString() });
    const payload = await response.json();
    payload.data[0].category = category;
    payload.meta.page = requestedPage;
    payload.meta.has_more = requestedPage === 1;
    await route.fulfill({ response, json: payload });
  });
  await page.goto("/en/cikkek/");
  await page
    .locator("#articles-results")
    .getByRole("link", { name: "Browser category" })
    .click();
  await expect(page.locator("#articles-next")).toBeVisible();
  await page.locator("#articles-next").click();
  await expect(page.locator("#articles-page")).toHaveText("Page 2");
  expect(new URL(page.url()).searchParams.get("category")).toBe(category);
  await page.getByRole("link", { name: "Browser article" }).click();
  await expect(page.locator("#article-title")).toHaveText("Browser article");
  await page.locator("#article-back").click();
  await expect(page.locator("#articles-page")).toHaveText("Page 2");
  const query = new URL(page.url()).searchParams;
  expect(query.get("page")).toBe("2");
  expect(query.get("category")).toBe(category);
  await page.locator("#articles-previous").click();
  await expect(page.locator("#articles-page")).toHaveText("Page 1");
  expect(new URL(page.url()).searchParams.get("category")).toBe(category);
});

test("a category with no display name does not create an empty link", async ({
  page,
}) => {
  await page.route(/\/api\/v1\/articles?\?/, async (route) => {
    const response = await route.fetch();
    const payload = await response.json();
    const articles = Array.isArray(payload.data)
      ? payload.data
      : [payload.data];
    for (const article of articles) {
      article.category = "";
      article.category_name = "";
      article.category_name_translation = {
        requested: "en",
        used: null,
        fallback: false,
        missing: true,
      };
    }
    await route.fulfill({ response, json: payload });
  });
  await page.goto("/en/cikkek/");
  await expect(
    page.getByRole("link", { name: "Browser article" }),
  ).toBeVisible();
  await expect(page.locator("#articles-results a")).toHaveCount(1);
  await page.getByRole("link", { name: "Browser article" }).click();
  await expect(page.locator("#article-meta")).toContainText(
    "Translation unavailable",
  );
  await expect(page.locator("#article-meta a")).toHaveCount(0);
});

test("article publication dates follow the page locale and UTC", async ({
  page,
}) => {
  let publishedAt: string | null = "2026-05-15T00:30:00+02:00";
  await page.route(/\/api\/v1\/article\?/, async (route) => {
    const response = await route.fetch();
    const payload = await response.json();
    payload.data.published_at = publishedAt;
    await route.fulfill({ response, json: payload });
  });
  for (const [lang, text] of [
    ["hu", "Közzétéve: 2026. máj. 14."],
    ["en", "Published: 14 May 2026"],
    ["de", "Veröffentlicht: 14.05.2026"],
  ] as const) {
    await page.goto(
      `/${lang}/cikkek/?${new URLSearchParams({ slug: "../browser-article" })}`,
    );
    await expect(page.locator("#article-meta")).toContainText(text);
  }
  publishedAt = null;
  await page.reload();
  await expect(page.locator("#article-meta")).toContainText("Kategorie:");
  await expect(page.locator("#article-meta")).not.toContainText(
    "Veröffentlicht:",
  );
});

test("article category indicates when no published translation exists", async ({
  page,
}) => {
  await page.route(/\/api\/v1\/articles?\?/, async (route) => {
    const response = await route.fetch();
    const payload = await response.json();
    const articles = Array.isArray(payload.data)
      ? payload.data
      : [payload.data];
    for (const article of articles) {
      article.category_name = article.category;
      article.category_name_translation = {
        requested: "hu",
        used: null,
        fallback: false,
        missing: true,
      };
    }
    await route.fulfill({ response, json: payload });
  });
  await page.goto("/hu/cikkek/");
  await expect(page.locator("#articles-results")).toContainText(
    "Kategória: e2e-news · Nincs fordítás",
  );
  await page.getByRole("link", { name: "Browser article" }).click();
  await expect(page.locator("#article-meta")).toContainText(
    "Kategória: e2e-news · Nincs fordítás",
  );
});

test("a stale article response cannot override a newer withdrawal", async ({
  page,
}) => {
  await page.addInitScript(() => {
    const fetchOriginal = window.fetch;
    let first = true;
    window.fetch = async (input, init) => {
      const requestUrl =
        typeof input === "string"
          ? input
          : input instanceof URL
            ? input.href
            : input.url;
      const response = await fetchOriginal(input, init);
      if (
        new URL(requestUrl, location.href).pathname === "/api/v1/article" &&
        first
      ) {
        first = false;
        await new Promise<void>((resolve) => {
          Object.defineProperty(window, "__releaseArticle", { value: resolve });
        });
      }
      return response;
    };
  });
  let requests = 0;
  await page.route(/\/api\/v1\/article\?/, async (route) => {
    requests++;
    if (requests === 1) await route.continue();
    else await route.fulfill({ status: 404, body: "not found" });
  });
  await page.goto("/hu/cikkek/?slug=..%2Fbrowser-article");
  await page.waitForFunction(
    () => typeof Reflect.get(window, "__releaseArticle") === "function",
  );
  await page.evaluate(() => {
    window.dispatchEvent(
      new PageTransitionEvent("pagehide", { persisted: true }),
    );
    window.dispatchEvent(
      new PageTransitionEvent("pageshow", { persisted: true }),
    );
  });
  await expect(page.locator("#articles-status")).toContainText(
    "már nem érhető el",
  );
  await page.evaluate(() => Reflect.get(window, "__releaseArticle")());
  await page.waitForTimeout(100);
  await expect(page.locator("#article-detail")).toBeHidden();
  await expect(page.locator("#article-body")).toBeEmpty();
  await expect(page.locator("#articles-status")).toContainText(
    "már nem érhető el",
  );
});

test("the catalogue filters and opens the vessel detail", async ({ page }) => {
  await page.goto("/hu/duna/hajok/");
  await expect(page.locator("#results")).toContainText("DUNA TEST");
  await page.locator('#filters input[name="q"]').fill("NO SUCH VESSEL");
  await page.locator("#filters").getByRole("button").click();
  await expect(page.locator("#results a")).toHaveCount(0);
  await expect(page.locator("#empty")).toBeVisible();
  await expect(page.locator("#feedback")).toBeHidden();
  await page.locator('#filters input[name="q"]').fill("DUNA TEST");
  await page.locator("#filters").getByRole("button").click();
  await expect(page.locator("#results a")).toHaveCount(1);
  await page.locator("#results a").click();
  await expect(page).toHaveURL(/\/hu\/hajos\/browser-test-vessel\//);
  await expect(page.locator("h1")).toContainText("DUNA TEST");
});

test("catalogue submission preserves the exact type code", async ({ page }) => {
  await page.goto("/hu/duna/hajok/");
  const code = " type /+ ";
  await page
    .locator('#filters select[name="type"]')
    .evaluate((select, value) => {
      if (!(select instanceof HTMLSelectElement))
        throw new Error("Missing type select");
      select.add(new Option("Test type", value));
      select.value = value;
    }, code);
  const response = page.waitForResponse((result) => {
    const url = new URL(result.url());
    return (
      url.pathname === "/api/v1/vessels" &&
      url.searchParams.get("type") === code
    );
  });
  await page.locator("#filters").getByRole("button").click();
  expect((await response).ok()).toBe(true);
  expect(new URL(page.url()).searchParams.get("type")).toBe(code);
});

test("catalogue search treats wildcard characters as literal text", async ({
  page,
}) => {
  await page.goto("/hu/duna/hajok/?q=DUNA%25TEST");
  await expect(page.locator("#results tr")).toHaveCount(0);
  await expect(page.locator("#empty")).toBeVisible();
});

test("catalogue search combines exact identifiers with area and operator filters", async ({
  page,
}) => {
  await page.goto("/hu/duna/hajok/");
  const operator = page.locator('#filters select[name="operator"]');
  await operator.selectOption({ label: "Browser test operator" });
  await page.locator('#filters input[name="q"]').fill("REG-EXACT-123");
  await page.locator("#filters").getByRole("button").click();
  await expect(page.locator("#results a")).toHaveCount(1);
  await expect(page.locator("#results")).toContainText("DUNA TEST");
  await page.locator('#filters input[name="q"]').fill("REG-EXACT");
  await page.locator("#filters").getByRole("button").click();
  await expect(page.locator("#results a")).toHaveCount(0);
  await expect(page.locator("#empty")).toBeVisible();
  await page.locator('#filters input[name="q"]').fill("zzq9z");
  await page.locator("#filters").getByRole("button").click();
  await expect(page.locator("#results a")).toHaveCount(1);
  await expect(page.locator("#results")).toContainText("DUNA TEST");
});

test("Balaton passenger capacity range is inclusive and survives the return link", async ({
  page,
}) => {
  await page.goto("/hu/balaton/hajok/");
  await page.locator('#filters input[name="min_passengers"]').fill("100");
  await page.locator('#filters input[name="max_passengers"]').fill("100");
  await page.locator("#filters").getByRole("button").click();
  await expect(page.locator("#results a")).toHaveCount(1);
  await expect(page.locator("#results")).toContainText("REGISTRY TEST");
  await page.locator("#results a").click();
  await clickBackToCatalog(page);
  await expect(
    page.locator('#filters input[name="min_passengers"]'),
  ).toHaveValue("100");
  await expect(
    page.locator('#filters input[name="max_passengers"]'),
  ).toHaveValue("100");
  await expect(page.locator("#results a")).toHaveCount(1);
  await page.goto(
    "/hu/balaton/hajok/?q=REGISTRY&min_passengers=120&max_passengers=80",
  );
  await expect(page.locator("#feedback")).toContainText(
    "Érvénytelen utaskapacitás-tartomány",
  );
  await expect(page.locator('#filters input[name="q"]')).toHaveValue(
    "REGISTRY",
  );
  await expect(
    page.locator('#filters input[name="min_passengers"]'),
  ).toHaveValue("120");
  await expect(
    page.locator('#filters input[name="max_passengers"]'),
  ).toHaveValue("80");
  await expect(page.locator("#results a")).toHaveCount(0);
  await page.locator('#filters input[name="min_passengers"]').fill("80");
  await page.locator('#filters input[name="max_passengers"]').fill("120");
  await page.locator("#filters").getByRole("button").click();
  await expect(page.locator("#results a")).toHaveCount(1);
  await page.goto("/hu/balaton/hajok/?min_passengers=abc&q=REGISTRY");
  await expect(page.locator("#feedback")).toContainText(
    "Érvénytelen utaskapacitás-tartomány",
  );
  await expect(
    page.locator('#filters input[name="min_passengers"]'),
  ).toHaveValue("abc");
  await expect(page.locator('#filters input[name="q"]')).toHaveValue(
    "REGISTRY",
  );
  await page.locator('#filters input[name="min_passengers"]').fill("80");
  await page.locator("#filters").getByRole("button").click();
  await expect(page.locator("#results a")).toHaveCount(1);
});

test("Balaton amenity filters preserve false and show known values on the detail", async ({
  page,
}) => {
  await page.goto("/hu/balaton/hajok/");
  await page.locator('#filters input[name="min_passengers"]').fill("80");
  await page.locator('#filters input[name="max_passengers"]').fill("120");
  await page
    .locator('#filters select[name="has_enclosed_deck"]')
    .selectOption("true");
  await page
    .locator('#filters select[name="has_toilet"]')
    .selectOption("false");
  await page
    .locator('#filters select[name="has_restaurant"]')
    .selectOption("true");
  const filtered = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === "/api/v1/vessels" &&
      url.searchParams.get("has_enclosed_deck") === "true" &&
      url.searchParams.get("has_toilet") === "false" &&
      url.searchParams.get("has_restaurant") === "true"
    );
  });
  await page.locator("#filters").getByRole("button").click();
  expect((await filtered).ok()).toBe(true);
  await expect(page.locator("#results a")).toHaveCount(1);
  await page
    .locator("#results")
    .getByRole("link", { name: "REGISTRY TEST" })
    .click();
  await expect(
    page.locator("dt", { hasText: "Zárt fedélzet" }).locator("+ dd"),
  ).toContainText("Igen");
  await expect(
    page.locator("dt", { hasText: "WC" }).locator("+ dd"),
  ).toContainText("Nem");
  await expect(
    page.locator("dt", { hasText: "WC" }).locator("+ dd"),
  ).toContainText("Üzemeltetői adat");
  await expect(
    page.locator("dt", { hasText: "Fedélzeti étterem" }).locator("+ dd"),
  ).toContainText("Igen");
  await expect(
    page.locator("dt", { hasText: "Fedélzeti étterem" }).locator("+ dd"),
  ).toContainText("Üzemeltetői adat");
  await clickBackToCatalog(page);
  await expect(
    page.locator('#filters select[name="has_enclosed_deck"]'),
  ).toHaveValue("true");
  await expect(page.locator('#filters select[name="has_toilet"]')).toHaveValue(
    "false",
  );
  await expect(
    page.locator('#filters select[name="has_restaurant"]'),
  ).toHaveValue("true");
  await expect(page.locator("#results")).toContainText("REGISTRY TEST");
  await page.locator('#filters input[name="min_passengers"]').fill("");
  await page.locator('#filters input[name="max_passengers"]').fill("");
  await page
    .locator('#filters select[name="has_enclosed_deck"]')
    .selectOption("");
  await page.locator('#filters select[name="has_toilet"]').selectOption("");
  await page
    .locator('#filters select[name="has_restaurant"]')
    .selectOption("false");
  const withoutRestaurant = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === "/api/v1/vessels" &&
      url.searchParams.get("has_restaurant") === "false"
    );
  });
  await page.locator("#filters").getByRole("button").click();
  expect((await withoutRestaurant).ok()).toBe(true);
  await expect(page.locator("#results")).not.toContainText("REGISTRY TEST");
  await expect(page.locator("#results")).toContainText("OTHER BALATON");
  await expect(page.locator("#results")).not.toContainText("AMENITY UNKNOWN");
  await page
    .locator("#results")
    .getByRole("link", { name: "OTHER BALATON" })
    .click();
  await expect(
    page.locator("dt", { hasText: "Fedélzeti étterem" }).locator("+ dd"),
  ).toContainText("Nem");
  await clickBackToCatalog(page);
  await expect(
    page.locator('#filters select[name="has_restaurant"]'),
  ).toHaveValue("false");
  await expect(page.locator("#results")).toContainText("OTHER BALATON");
  await page.goto("/hu/hajos/balaton-unknown-amenities/");
  await expect(
    page.locator("dt", { hasText: "Zárt fedélzet" }).locator("+ dd"),
  ).toContainText("Nincs adat");
  await expect(
    page.locator("dt", { hasText: "WC" }).locator("+ dd"),
  ).toContainText("Nincs adat");
  await expect(
    page.locator("dt", { hasText: "Fedélzeti étterem" }).locator("+ dd"),
  ).toContainText("Nincs adat");
});

test("reported accessibility filters and detail retain their stated limits", async ({
  page,
}) => {
  const withAccessibility = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === "/api/v1/vessels" &&
      url.searchParams.get("has_reported_accessibility") === "true"
    );
  });
  await page.goto("/hu/balaton/hajok/?has_reported_accessibility=true");
  expect((await withAccessibility).ok()).toBe(true);
  await expect(page.locator("#feedback")).toBeHidden();
  await expect(page.locator("#results")).toContainText("REGISTRY TEST");
  await expect(page.locator("#results")).not.toContainText("AMENITY UNKNOWN");
  await expect(page.locator("#accessibility-note")).toContainText(
    "nem igazolja konkrét fogyatékossági típusnak",
  );
  await page
    .locator("#results")
    .getByRole("link", { name: "REGISTRY TEST" })
    .click();
  await expect(
    page.locator("dt", { hasText: "Jelzett akadálymentesség" }).locator("+ dd"),
  ).toContainText("Igen");
  await expect(
    page.locator("dt", { hasText: "Jelzett akadálymentesség" }).locator("+ dd"),
  ).toContainText("Üzemeltetői adat");
  await expect(page.locator("main")).toContainText("aktuális elérhetőséget");
  await clickBackToCatalog(page);
  await expect(
    page.locator('#filters select[name="has_reported_accessibility"]'),
  ).toHaveValue("true");
  await page
    .locator('#filters select[name="has_reported_accessibility"]')
    .selectOption("false");
  const withoutAccessibility = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === "/api/v1/vessels" &&
      url.searchParams.get("has_reported_accessibility") === "false"
    );
  });
  await page.locator("#filters").getByRole("button").click();
  expect((await withoutAccessibility).ok()).toBe(true);
  await expect(page.locator("#feedback")).toBeHidden();
  await expect(page.locator("#results")).toContainText("OTHER BALATON");
  await expect(page.locator("#results")).not.toContainText("REGISTRY TEST");
  await expect(page.locator("#results")).not.toContainText("AMENITY UNKNOWN");
  await page
    .locator("#results")
    .getByRole("link", { name: "OTHER BALATON" })
    .click();
  await expect(
    page.locator("dt", { hasText: "Jelzett akadálymentesség" }).locator("+ dd"),
  ).toContainText("Nem");
  await clickBackToCatalog(page);
  await expect(
    page.locator('#filters select[name="has_reported_accessibility"]'),
  ).toHaveValue("false");
  await page.goto("/hu/hajos/balaton-unknown-amenities/");
  await expect(
    page.locator("dt", { hasText: "Jelzett akadálymentesség" }).locator("+ dd"),
  ).toContainText("Nincs adat");
  for (const [lang, label, note] of [
    ["en", "Reported accessibility", "specific disability"],
    ["de", "Gemeldete Barrierefreiheit", "bestimmte Behinderung"],
  ] as const) {
    await page.goto(`/${lang}/balaton/hajok/`);
    await expect(page.getByLabel(label)).toBeVisible();
    await expect(page.locator("#accessibility-note")).toContainText(note);
    await page.goto(`/${lang}/hajos/balaton-registry-vessel/`);
    await expect(
      page.locator("dt", { hasText: label }).locator("+ dd"),
    ).toBeVisible();
    await expect(page.locator("main")).toContainText(note);
  }
  await page.goto(
    "/hu/balaton/hajok/?has_reported_accessibility=unknown&q=REGISTRY",
  );
  await expect(page.locator("#feedback")).toContainText(
    "Érvénytelen szolgáltatásszűrő",
  );
  await expect(page.locator("#results a")).toHaveCount(0);
  await page.goto("/hu/duna/hajok/?has_reported_accessibility=false");
  await expect(page.locator("#feedback")).toContainText(
    "Érvénytelen szolgáltatásszűrő",
  );
  await expect(page.locator("#results a")).toHaveCount(0);
});

test("vessel type pages lead to an exact catalogue filter", async ({
  page,
}) => {
  await page.goto("/hu/duna/hajok/");
  await page.getByRole("link", { name: "Hajótípusok", exact: true }).click();
  await page.locator("main li a").first().click();
  const code = await page.locator("main dl dd").first().textContent();
  expect(code).toBeTruthy();
  const request = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === "/api/v1/vessels" &&
      url.searchParams.get("type") === code
    );
  });
  await page.getByRole("link", { name: "Hajók a katalógusban: Duna" }).click();
  expect((await request).ok()).toBe(true);
  await expect(page.locator('#filters select[name="type"]')).toHaveValue(code!);
});

test("vessel type pages are accessible on mobile", async ({ page }) => {
  await page.goto("/hu/hajotipusok/");
  const typeUrl = await page.locator("main li a").first().getAttribute("href");
  expect(typeUrl).toBeTruthy();
  for (const path of ["/hu/hajotipusok/", typeUrl!]) {
    await page.goto(path);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
    expect(
      (
        await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
          .analyze()
      ).violations,
    ).toEqual([]);
  }
});

test("vessel detail links to the matching translated vessel type", async ({
  page,
}) => {
  await page.goto("/hu/hajos/browser-test-vessel/");
  const typeLink = page.locator('main .intro a[href*="/hajotipusok/"]');
  await expect(typeLink).toHaveCount(1);
  const name = await typeLink.textContent();
  await typeLink.click();
  await expect(page.locator("h1")).toHaveText(name!);
});

test("operator directory filters each catalogue without assuming fleet area", async ({
  page,
}) => {
  await page.goto("/hu/duna/hajok/");
  await page.getByRole("link", { name: "Üzemeltetők", exact: true }).click();
  const operator = page
    .locator("main > section > ul > li")
    .filter({ hasText: "Browser test operator" });
  await expect(operator).toHaveCount(1);
  const dunaLink = operator.getByRole("link", {
    name: "Hajók a katalógusban: Duna",
  });
  const dunaHref = await dunaLink.getAttribute("href");
  const id = new URL(dunaHref!, page.url()).searchParams.get("operator");
  expect(id).toBeTruthy();
  await dunaLink.click();
  await expect(page.locator('#filters select[name="operator"]')).toHaveValue(
    id!,
  );
  await expect(page.locator("#results")).toContainText("DUNA TEST");
  await page.goto("/hu/uzemeltetok/");
  await page
    .locator("main > section > ul > li")
    .filter({ hasText: "Browser test operator" })
    .getByRole("link", { name: "Hajók a katalógusban: Balaton" })
    .click();
  await expect(page.locator('#filters select[name="operator"]')).toHaveValue(
    id!,
  );
  await expect(page.locator("#results a")).toHaveCount(0);
  await expect(page.locator("#empty")).toBeVisible();
});

test("operator directory wraps long names and is accessible on mobile", async ({
  page,
}) => {
  await page.goto("/hu/uzemeltetok/");
  await page
    .locator("main > section > ul > li > span")
    .first()
    .evaluate((element) => {
      element.textContent = "VeryLongOperatorName".repeat(30);
    });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  expect(
    (
      await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
        .analyze()
    ).violations,
  ).toEqual([]);
});

test("vessel operator links to the filtered catalogue", async ({ page }) => {
  await page.goto("/hu/hajos/browser-test-vessel/");
  const link = page.locator('a[href*="/duna/hajok/?operator="]');
  await expect(link).toHaveCount(1);
  const href = await link.getAttribute("href");
  const operatorId = new URL(href!, page.url()).searchParams.get("operator");
  await link.click();
  await expect(page.locator('#filters select[name="operator"]')).toHaveValue(
    operatorId!,
  );
  await expect(page.locator("#results")).toContainText("DUNA TEST");
});

test("river section pages lead to the home-section filtered catalogue", async ({
  page,
}) => {
  await page.goto("/hu/duna/hajok/");
  await page.getByRole("link", { name: "Dunai folyószakaszok" }).click();
  await page.getByRole("link", { name: "Budapest - Csepel" }).click();
  await expect(page.locator("h1")).toHaveText("Budapest - Csepel");
  await expect(page.locator("main")).toContainText(
    "nem aktuális hajózási tájékoztatás",
  );
  const sectionId = new URL(page.url()).pathname.match(/\/s-(\d+)\//)?.[1];
  expect(sectionId).toBeTruthy();
  await page
    .getByRole("link", { name: "Hazai szakaszhoz rendelt hajók" })
    .click();
  await expect(page.locator('#filters select[name="section"]')).toHaveValue(
    sectionId!,
  );
  await expect(page.locator("#results")).toContainText("DUNA TEST");
  await expect(page.locator("#results")).not.toContainText("ENGLISH ONLY");
});

test("river section pages are accessible on mobile", async ({ page }) => {
  await page.goto("/hu/szakaszok/");
  const sectionUrl = await page
    .getByRole("link", { name: "Budapest - Csepel" })
    .getAttribute("href");
  expect(sectionUrl).toBeTruthy();
  for (const path of ["/hu/szakaszok/", sectionUrl!]) {
    await page.goto(path);
    await expect(page.getByRole("search")).toHaveCount(1);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
    expect(
      (
        await new AxeBuilder({ page })
          .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
          .analyze()
      ).violations,
    ).toEqual([]);
  }
});

test("river section search keeps the language and Danube area", async ({
  page,
}) => {
  await page.goto("/hu/szakaszok/");
  const sectionUrl = await page
    .getByRole("link", { name: "Budapest - Csepel" })
    .getAttribute("href");
  expect(sectionUrl).toBeTruthy();
  for (const path of ["/hu/szakaszok/", sectionUrl!]) {
    await page.goto(path);
    await page.getByRole("search").getByRole("searchbox").fill("87654321");
    await page.getByRole("search").getByRole("button").click();
    await expect(page).toHaveURL(/\/hu\/duna\/kereses\/\?q=87654321$/);
    await expect(page.locator("#search-results")).toContainText("DUNA TEST");
  }
});

test("movement filtering preserves unknown positions and the catalogue URL", async ({
  page,
}) => {
  await page.goto("/hu/duna/hajok/");
  const movement = page.locator('#filters select[name="moving"]');
  await movement.selectOption("true");
  await page.locator("#filters").getByRole("button").click();
  await expect(page.locator("#results")).not.toContainText("DUNA TEST");
  await movement.selectOption("false");
  await page.locator("#filters").getByRole("button").click();
  await expect(page.locator("#results")).toContainText("DUNA TEST");
  await expect(page).toHaveURL(/moving=false/);
  await page
    .locator("#results")
    .getByRole("link", { name: "DUNA TEST" })
    .click();
  await expect(page).toHaveURL(/\/hu\/hajos\/browser-test-vessel\//);
  expect(
    new URLSearchParams(
      new URL(page.url()).searchParams.get("catalog_query") ?? "",
    ).get("moving"),
  ).toBe("false");
  await page.goBack();
  await expect(movement).toHaveValue("false");
  await expect(page.locator("#results")).toContainText("DUNA TEST");
});

test("the catalogue offers only locations for the chosen waterway", async ({
  page,
}) => {
  await page.goto("/hu/duna/hajok/");
  const section = page.locator('#filters select[name="section"]');
  await expect(section).toBeVisible();
  await expect(page.locator('#filters select[name="basin"]')).toHaveCount(0);
  await expect(section).toContainText("Budapest - Csepel");
  await expect(section).not.toContainText("Keszthely");
  const id = await section
    .getByRole("option", { name: "Budapest - Csepel", exact: true })
    .getAttribute("value");
  expect(id).toBeTruthy();
  await section.selectOption(id!);
  const sectionResponse = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === "/api/v1/vessels" &&
      url.searchParams.get("section") === id
    );
  });
  await page.locator("#filters").getByRole("button").click();
  await expect(page).toHaveURL(new RegExp(`section=${id}`));
  expect((await sectionResponse).ok()).toBe(true);
  await expect(page.locator("#results")).toContainText("DUNA TEST");
  await expect(page.locator("#results")).not.toContainText("ENGLISH ONLY");
  await page.goto("/hu/balaton/hajok/");
  await expect(page.locator('#filters select[name="section"]')).toHaveCount(0);
  const basin = page.locator('#filters select[name="basin"]');
  await expect(basin).toContainText("Balatoni medence");
  await expect(basin).not.toContainText("Dunakulcs");
  const basinId = await basin
    .getByRole("option", { name: "Balatoni medence", exact: true })
    .getAttribute("value");
  expect(basinId).toBeTruthy();
  await expect(page.locator("#results")).toContainText("OTHER BALATON");
  await basin.selectOption(basinId!);
  const filteredResponse = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === "/api/v1/vessels" &&
      url.searchParams.get("basin") === basinId
    );
  });
  await page.locator("#filters").getByRole("button").click();
  expect((await filteredResponse).ok()).toBe(true);
  await expect(page.locator("#results")).toContainText("REGISTRY TEST");
  await expect(page.locator("#results")).not.toContainText("OTHER BALATON");
});

test("the German detail has canonical metadata and is indexable", async ({
  page,
  request,
}) => {
  const response = await page.goto("/de/hajos/browser-test-vessel/");
  expect(response).not.toBeNull();
  expect(response?.headers()["x-robots-tag"] ?? "").not.toMatch(/noindex/i);
  const robots = await page
    .locator('meta[name="robots" i]')
    .evaluateAll((tags) =>
      tags.map((tag) => tag.getAttribute("content") ?? ""),
    );
  expect(robots.join(",")).not.toMatch(/noindex/i);
  await expect(page.locator("html")).toHaveAttribute("lang", "de");
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute(
    "href",
    `${test.info().project.use.baseURL}/de/hajos/browser-test-vessel/`,
  );
  await expect(page.locator('link[hreflang="hu"]')).toHaveCount(1);
  const sitemap = await request.get("/sitemap-1.xml");
  expect(sitemap.ok()).toBe(true);
  expect(await sitemap.text()).toContain("/de/hajos/browser-test-vessel/");
});

test("the detail shows the actual draught reference and AIS dimension warning", async ({
  page,
}) => {
  await page.goto("/hu/hajos/browser-test-vessel/");
  const technical = page
    .locator("section")
    .filter({ has: page.getByRole("heading", { name: "Műszaki adatok" }) });
  await expect(technical).toContainText("Merülés referenciája: RNW");
  await expect(technical).toContainText(
    "Az AIS-forrású méret konvojméretet is jelenthet.",
  );
  const eta = page
    .locator("dt", { hasText: "Várható érkezés" })
    .locator("+ dd");
  await expect(eta).toContainText("2026");
  await expect(eta).toContainText("10:30");
  await expect(eta).toContainText("UTC");
  await page.goto("/de/hajos/browser-test-vessel/");
  await expect(
    page.getByRole("link", { name: "Böngészős zsilip" }),
  ).toHaveAttribute("href", /^\/hu\/zsilipek\/z-\d+\/$/);
  await expect(
    page.getByText("Die Hafenzuordnung belegt", { exact: false }),
  ).toBeVisible();
  await expect(page.locator("main")).toContainText("Tiefgangsbezug: RNW");
  await expect(page.locator("main")).toContainText(
    "Eine AIS-Abmessung kann sich auf einen Schiffsverband beziehen.",
  );
  await expect(page.locator("main")).toContainText("Land des Betreibers");
  await expect(page.locator("main")).toContainText("Deutschland (DE)");
  await expect(page.locator("main")).toContainText("Ungarn (HU)");
});

test("x-default targets the first available vessel language", async ({
  page,
  request,
}) => {
  await page.goto("/en/hajos/english-only-vessel/");
  const expected = `${test.info().project.use.baseURL}/en/hajos/english-only-vessel/`;
  await expect(page.locator('link[hreflang="x-default"]')).toHaveAttribute(
    "href",
    expected,
  );
  await expect(page.locator('link[hreflang="hu"]')).toHaveCount(0);
  const sitemap = await request.get("/sitemap-1.xml");
  const xml = await sitemap.text();
  expect(xml).toContain(`hreflang="x-default" href="${expected}"`);
  expect(xml.split(`<loc>${expected}</loc>`)).toHaveLength(2);
});

test("the Balaton detail highlights registration history without assuming current status", async ({
  page,
}) => {
  await page.goto("/hu/hajos/balaton-registry-vessel/");
  const identifiers = page.locator("section").filter({
    has: page.getByRole("heading", { name: "Azonosítók", exact: true }),
  });
  await expect(identifiers).toContainText("Nemzeti lajstromszám");
  await expect(identifiers).toContainText("OLD-1");
  await expect(identifiers).toContainText("1980. jan. 1.");
  await expect(identifiers).toContainText("2000. jan. 1.");
  await expect(identifiers).toContainText("NEW-2");
  await expect(identifiers).toContainText("Nincs lezárva");
});

test("correction feedback is saved and rate limiting is reported", async ({
  page,
}) => {
  await page.goto("/hu/duna/kereses/?q=no-such-vessel");
  await expect(page.locator("#search-empty-actions")).toBeVisible();
  await page
    .locator("#search-correction-body")
    .fill("browser e2e missing vessel");
  await page.locator("#search-correction-form").getByRole("button").click();
  await expect(page.locator("#search-correction-status")).toHaveText(
    "Köszönjük, az észrevételt rögzítettük.",
  );
  await page.goto("/hu/hajos/browser-test-vessel/");
  const body = page.locator("#correction-body");
  const submit = page.locator("#send-correction");
  const status = page.locator("#correction-status");
  for (let index = 1; index <= 4; index++) {
    await body.fill(`browser e2e feedback ${index}`);
    await submit.click();
    await expect(status).toHaveText("Köszönjük, az észrevételt rögzítettük.");
    await expect(body).toHaveValue("");
  }
  await body.fill("browser e2e feedback 5");
  await submit.click();
  await expect(status).toHaveText(
    "Túl sok észrevétel érkezett. Próbáld újra később.",
  );
  await expect(body).toHaveValue("browser e2e feedback 5");
});

test("editor feedback view requires a session and renders feedback as text", async ({
  page,
}) => {
  let authorized = false;
  const record = {
    id: 123,
    id_text: "123",
    vessel_id: null,
    vessel_id_text: null,
    subject: "data_correction",
    category: "data_correction",
    body: "<img src=x onerror=alert(1)>",
    status: "new",
    created_at: "2026-01-01T00:00:00Z",
    handled_at: null,
  };
  await page.route(
    /\/api\/admin\/v1\/feedback(?:\/123)?(?:\?.*)?$/,
    (route) => {
      const request = route.request();
      const origin = new URL(page.url()).origin;
      const headers = {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Credentials": "true",
      };
      if (!authorized) return route.fulfill({ status: 401, headers });
      const detail = new URL(request.url()).pathname.endsWith("/123");
      return route.fulfill({
        status: 200,
        headers,
        json: detail
          ? { data: record, meta: { total: null, translation_fallback: null } }
          : {
              data: [record],
              meta: {
                total: null,
                page: 1,
                per_page: 50,
                has_more: false,
                area_hint: null,
              },
            },
      });
    },
  );
  await page.goto("/szerkeszto/visszajelzesek/");
  await expect(page.locator("#editor-feedback-status")).toContainText(
    "Érvényes szerkesztői munkamenet szükséges",
  );
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute(
    "content",
    "noindex, nofollow",
  );
  authorized = true;
  await page.locator("#feedback-filter select").selectOption("new");
  await page.locator("#feedback-filter button").click();
  await page.locator("#editor-feedback-list button").click();
  await expect(page.locator("#editor-feedback-body")).toHaveText(record.body);
  await expect(page.locator("#editor-feedback-meta")).toContainText(
    "Tárgy: data_correction · Kategória: data_correction",
  );
  await expect(page.locator("#editor-feedback-body img")).toHaveCount(0);
  await page.locator("#editor-feedback-back").click();
  await expect(page.locator("#editor-feedback-list button")).toHaveText(
    "#123 · Új",
  );
  authorized = false;
  await page.locator("#feedback-filter button").click();
  await expect(page.locator("#editor-feedback-list")).toBeEmpty();
  await expect(page.locator("#editor-feedback-status")).toContainText(
    "Érvényes szerkesztői munkamenet szükséges",
  );
});

test("editor feedback supports paging and recovering from failed requests", async ({
  page,
}) => {
  let failure = 0;
  const requests: string[] = [];
  await page.addInitScript(() => {
    const fetchOriginal = window.fetch;
    window.fetch = (input, init) => {
      if (
        (input instanceof Request ? input.url : String(input)).includes(
          "/api/admin/v1/feedback",
        )
      ) {
        (
          window as Window & { editorFetchOptions?: unknown }
        ).editorFetchOptions = {
          credentials:
            init?.credentials ??
            (input instanceof Request ? input.credentials : undefined),
          cache:
            init?.cache ?? (input instanceof Request ? input.cache : undefined),
          referrerPolicy:
            init?.referrerPolicy ??
            (input instanceof Request ? input.referrerPolicy : undefined),
        };
      }
      return fetchOriginal(input, init);
    };
  });
  await page.route(
    /\/api\/admin\/v1\/feedback(?:\/\d+)?(?:\?.*)?$/,
    (route) => {
      const url = new URL(route.request().url());
      requests.push(url.pathname + url.search);
      const headers = {
        "Access-Control-Allow-Origin": new URL(page.url()).origin,
        "Access-Control-Allow-Credentials": "true",
      };
      if (failure) return route.fulfill({ status: failure, headers });
      const currentPage = Number(url.searchParams.get("page") || 1);
      const record = {
        id: url.pathname.endsWith("/122") || currentPage === 2 ? 122 : 123,
        id_text:
          url.pathname.endsWith("/122") || currentPage === 2 ? "122" : "123",
        vessel_id: null,
        vessel_id_text: null,
        subject: "correction",
        category: "data_correction",
        body: "text",
        status: "new",
        created_at: "2026-01-01T00:00:00Z",
        handled_at: null,
      };
      return route.fulfill({
        status: 200,
        headers,
        json: url.pathname.endsWith("/122")
          ? { data: record }
          : {
              data: [record],
              meta: { page: currentPage, has_more: currentPage === 1 },
            },
      });
    },
  );
  await page.goto("/szerkeszto/visszajelzesek/");
  await expect(page.locator("#editor-feedback-list")).toContainText("#123");
  expect(
    await page.evaluate(
      () =>
        (window as Window & { editorFetchOptions?: unknown })
          .editorFetchOptions,
    ),
  ).toEqual({
    credentials: "include",
    cache: "no-store",
    referrerPolicy: "no-referrer",
  });
  await page.locator("#feedback-filter select").selectOption("new");
  await page.locator("#feedback-filter button").click();
  await expect
    .poll(() => requests.some((url) => url.includes("status=new")))
    .toBe(true);
  await page.locator("#editor-feedback-next").click();
  await expect(page.locator("#editor-feedback-list")).toContainText("#122");
  failure = 503;
  await page.locator("#editor-feedback-list button").click();
  await expect(page.locator("#editor-feedback-status")).toContainText(
    "nem érhetők el",
  );
  await expect(page.locator("#editor-feedback-back")).toBeVisible();
  failure = 0;
  await page.locator("#editor-feedback-retry").click();
  await expect(page.locator("#editor-feedback-title")).toHaveText(
    "Visszajelzés #122",
  );
  await page.locator("#editor-feedback-back").click();
  await expect(page.locator("#editor-feedback-list")).toContainText("#122");
  failure = 403;
  await page.locator("#editor-feedback-previous").click();
  await expect(page.locator("#editor-feedback-status")).toContainText(
    "nem engedélyezett",
  );
  failure = 0;
  await page.locator("#editor-feedback-back").click();
  await expect(page.locator("#editor-feedback-list")).toContainText("#122");
  failure = 403;
  await page.locator("#editor-feedback-previous").click();
  await expect(page.locator("#editor-feedback-status")).toContainText(
    "nem engedélyezett",
  );
  failure = 0;
  await page.locator("#editor-feedback-retry").click();
  await expect(page.locator("#editor-feedback-list")).toContainText("#123");
});

test("editor feedback clears sensitive content and ignores stale responses on pagehide", async ({
  page,
}) => {
  let releaseDetail: () => void = () => {};
  const delayedDetail = new Promise<void>((resolve) => {
    releaseDetail = resolve;
  });
  let detailRequested: () => void = () => {};
  const requested = new Promise<void>((resolve) => {
    detailRequested = resolve;
  });
  let detailFinished: () => void = () => {};
  const finished = new Promise<void>((resolve) => {
    detailFinished = resolve;
  });
  const record = {
    id: 123,
    id_text: "123",
    vessel_id: null,
    vessel_id_text: null,
    subject: "correction",
    category: "data_correction",
    body: "private feedback",
    status: "new",
    created_at: "2026-01-01T00:00:00Z",
    handled_at: null,
  };
  await page.route(
    /\/api\/admin\/v1\/feedback(?:\/123)?(?:\?.*)?$/,
    async (route) => {
      const detail = new URL(route.request().url()).pathname.endsWith("/123");
      if (detail) {
        detailRequested();
        await delayedDetail;
      }
      await route
        .fulfill({
          status: 200,
          headers: {
            "Access-Control-Allow-Origin": new URL(page.url()).origin,
            "Access-Control-Allow-Credentials": "true",
          },
          json: detail
            ? { data: record }
            : { data: [record], meta: { page: 1, has_more: false } },
        })
        .catch(() => {
          // The request may already have been aborted by pagehide.
        });
      if (detail) detailFinished();
    },
  );
  await page.goto("/szerkeszto/visszajelzesek/");
  await page.locator("#editor-feedback-list button").click();
  await requested;
  await page.evaluate(() =>
    window.dispatchEvent(new PageTransitionEvent("pagehide")),
  );
  releaseDetail();
  await page.evaluate(() =>
    window.dispatchEvent(
      new PageTransitionEvent("pageshow", { persisted: true }),
    ),
  );
  await finished;
  await expect(page.locator("#editor-feedback-list")).toContainText("#123");
  await expect(page.locator("#editor-feedback-detail")).toBeHidden();
  await expect(page.locator("#editor-feedback-body")).toBeEmpty();
});

test("editor feedback uses exact bigint identifiers and rejects malformed ones", async ({
  page,
}) => {
  const maxId = "9223372036854775807";
  let valid = true;
  const requested: string[] = [];
  await page.route(
    /\/api\/admin\/v1\/feedback(?:\/\d+)?(?:\?.*)?$/,
    (route) => {
      const url = new URL(route.request().url());
      requested.push(url.pathname);
      const record = {
        id: Number(maxId),
        id_text: valid ? maxId : "9223372036854775808",
        vessel_id: Number(maxId),
        vessel_id_text: maxId,
        subject: "correction",
        category: "data_correction",
        body: "text",
        status: "new",
        created_at: "2026-01-01T00:00:00Z",
        handled_at: null,
      };
      return route.fulfill({
        status: 200,
        headers: {
          "Access-Control-Allow-Origin": new URL(page.url()).origin,
          "Access-Control-Allow-Credentials": "true",
        },
        json: url.pathname.endsWith(`/${maxId}`)
          ? { data: record }
          : { data: [record], meta: { page: 1, has_more: false } },
      });
    },
  );
  await page.goto("/szerkeszto/visszajelzesek/");
  await expect(page.locator("#editor-feedback-list")).toContainText(
    `#${maxId}`,
  );
  await page.locator("#editor-feedback-list button").click();
  await expect(page.locator("#editor-feedback-title")).toHaveText(
    `Visszajelzés #${maxId}`,
  );
  await expect(page.locator("#editor-feedback-meta")).toContainText(
    `Hajóazonosító: ${maxId}`,
  );
  expect(requested).toContain(`/api/admin/v1/feedback/${maxId}`);
  valid = false;
  await page.locator("#editor-feedback-back").click();
  await expect(page.locator("#editor-feedback-status")).toContainText(
    "nem érhetők el",
  );
  await expect(page.locator("#editor-feedback-list")).toBeEmpty();
});

test("correction feedback failures preserve the user's text", async ({
  page,
}) => {
  await page.route(/\/api\/v1\/feedback$/, (route) =>
    route.fulfill({ status: 503, body: "unavailable" }),
  );
  await page.goto("/hu/hajos/browser-test-vessel/");
  await page.locator("#correction-body").fill("Unsaved suggestion");
  await page.locator("#send-correction").click();
  await expect(page.locator("#correction-status")).toHaveText(
    "Az észrevételt nem sikerült elküldeni. Próbáld újra később.",
  );
  await expect(page.locator("#correction-body")).toHaveValue(
    "Unsaved suggestion",
  );
});

test("feedback requires a valid creation response and preserves later edits", async ({
  page,
}) => {
  let release: () => void = () => {};
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(/\/api\/v1\/feedback$/, async (route) => {
    await pending;
    await route.fulfill({ status: 201, json: { id: 1, status: "new" } });
  });
  await page.goto("/hu/hajos/browser-test-vessel/");
  const body = page.locator("#correction-body");
  await body.fill("First suggestion");
  await page.locator("#send-correction").click();
  await expect(page.locator("#send-correction")).toBeDisabled();
  await body.fill("Edited while sending");
  release();
  await expect(page.locator("#correction-status")).toHaveText(
    "Köszönjük, az észrevételt rögzítettük.",
  );
  await expect(body).toHaveValue("Edited while sending");

  for (const { status, body: responseBody } of [
    { status: 200, body: "not a feedback response" },
    { status: 201, body: "not a feedback response" },
    { status: 201, body: JSON.stringify({ id: 1, status: "incorrect" }) },
    { status: 201, body: JSON.stringify({ id: "1", status: "new" }) },
  ]) {
    await page.unrouteAll();
    await page.route(/\/api\/v1\/feedback$/, (route) =>
      route.fulfill({ status, body: responseBody }),
    );
    await page.locator("#send-correction").click();
    await expect(page.locator("#correction-status")).toHaveText(
      "Az észrevételt nem sikerült elküldeni. Próbáld újra később.",
    );
    await expect(body).toHaveValue("Edited while sending");
  }
});

test("live catalogue and search mark type and operator translations", async ({
  page,
}) => {
  for (const [path, selector] of [
    ["/api/v1/vessels?", "#results"],
    ["/api/v1/search?", "#search-results"],
  ] as const) {
    let missing = false;
    let noOperator = false;
    await page.route(
      (url) => url.pathname + "?" === path,
      async (route) => {
        const response = await route.fetch();
        const body = await response.json();
        for (const vessel of body.data) {
          vessel.vessel_type_name = missing ? "SHIP" : "Ship";
          vessel.vessel_type_name_language = missing ? null : "en";
          vessel.vessel_type_name_fallback = true;
          vessel.operator_name = missing ? null : "Operator";
          vessel.operator_name_translation = noOperator
            ? null
            : {
                requested: "hu",
                used: missing ? null : "en",
                fallback: !missing,
                missing,
              };
        }
        await route.fulfill({ response, json: body });
      },
    );
    const url = path.includes("search")
      ? "/hu/duna/kereses/?q=87654321"
      : "/hu/duna/hajok/?q=87654321";
    await page.goto(url);
    const cell = page.locator(`${selector} tr td:nth-child(2)`).first();
    await expect(cell.locator("span")).toHaveAttribute("lang", "en");
    await expect(cell).toContainText("Ship · Más nyelven: EN");
    const operator = page.locator(`${selector} tr td:nth-child(4)`).first();
    await expect(operator.locator("span")).toHaveAttribute("lang", "en");
    await expect(operator).toContainText("Operator · Más nyelven: EN");
    missing = true;
    await page.reload();
    await expect(cell).toContainText("SHIP · Nincs fordítás");
    await expect(cell.locator("span")).not.toHaveAttribute("lang");
    await expect(operator).toContainText("Nincs adat · Nincs fordítás");
    await expect(operator.locator("span")).not.toHaveAttribute("lang");
    noOperator = true;
    await page.reload();
    await expect(operator).toHaveText("Nincs adat");
    await page.unrouteAll();
  }
});

test("global search finds an exact ENI and respects the waterway", async ({
  page,
}) => {
  await page.goto("/hu/duna/hajok/");
  await page.getByRole("search").getByRole("searchbox").fill("87654321");
  await page.getByRole("search").getByRole("button").click();
  await expect(page.locator("#search-results a")).toHaveText("DUNA TEST");
  await expect(page.locator("#search-feedback")).toHaveText("Találatok: 1.");
  await expect(page.locator("#search-empty-actions")).toBeHidden();
  await page.getByRole("search").getByRole("searchbox").fill("DUNA");
  await page.getByRole("search").getByRole("button").click();
  await expect(page.locator("#search-results a")).toHaveText("DUNA TEST");
  await page.getByRole("search").getByRole("searchbox").fill("87654321");
  await page.getByRole("search").getByRole("button").click();
  await expect(page.locator("#search-results a")).toHaveText("DUNA TEST");
  await page.getByRole("link", { name: "Balaton", exact: true }).click();
  await expect(page.locator("#search-results a")).toHaveCount(0);
  await expect(page.locator("#search-feedback")).toContainText(
    "A másik vízterületen található egyezés.",
  );
  await expect(page.locator("#search-empty-actions a").first()).toHaveAttribute(
    "href",
    "/hu/balaton/hajok/",
  );
  await page.getByRole("link", { name: "Duna", exact: true }).click();
  await expect(page.locator("#search-results a")).toHaveText("DUNA TEST");
  await page.locator("#search-results a").click();
  await expect(page).toHaveURL(
    /\/hu\/hajos\/browser-test-vessel\/\?search_area=duna&search_query=87654321$/,
  );
});

test("global search treats wildcard characters as literal text", async ({
  page,
}) => {
  await page.goto("/hu/duna/kereses/?q=%25%25");
  await expect(page.locator("#search-results tr")).toHaveCount(0);
  await expect(page.locator("#search-feedback")).toContainText("%%");
  await expect(page.locator("#search-feedback")).not.toContainText(
    "A másik vízterületen található egyezés",
  );
});

test("global search reports API failures instead of an empty result", async ({
  page,
}) => {
  await page.route(/\/api\/v1\/search\?/, (route) =>
    route.fulfill({ status: 503, body: "unavailable" }),
  );
  await page.goto("/hu/duna/kereses/?q=DUNA");
  await expect(page.locator("#search-feedback")).toHaveText(
    "A keresés nem érhető el. Próbáld újra később.",
  );
  await expect(page.locator("#search-results a")).toHaveCount(0);
  await expect(page.locator("#search-empty-actions")).toBeHidden();
  await page.goto("/hu/duna/kereses/?q=%F0%9F%9A%A2");
  await expect(page.locator("#search-feedback")).toHaveText(
    "Adj meg legalább két karaktert.",
  );
  await expect(page.locator("#search-empty-actions")).toBeHidden();
});

test("empty search offers the localised catalogue and treats the query as text", async ({
  page,
}) => {
  const query = '<img src=x onerror="alert(1)">';
  for (const lang of ["hu", "en", "de"]) {
    for (const area of ["duna", "balaton"]) {
      await page.goto(
        `/${lang}/${area}/kereses/?${new URLSearchParams({ q: query })}`,
      );
      const feedback = page.locator("#search-feedback");
      await expect(feedback).toContainText(query);
      await expect(feedback.locator("img")).toHaveCount(0);
      const link = page.locator("#search-empty-actions a").first();
      await expect(link).toBeVisible();
      await expect(link).toHaveAttribute("href", `/${lang}/${area}/hajok/`);
      await expect(
        page.locator("#search-empty-actions a").last(),
      ).toHaveAttribute("href", `/${lang}/kikotok/?area=${area}`);
    }
  }
  await page.getByRole("link", { name: "Donau", exact: true }).click();
  await expect(page.locator("#search-feedback")).toContainText(query);
  expect(new URL(page.url()).searchParams.get("q")).toBe(query);
  await page.getByRole("link", { name: "Donau", exact: true }).focus();
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  await expect(page.locator("#search-empty-actions a").first()).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/de\/duna\/hajok\/$/);

  const longQuery = "z".repeat(360);
  await page.goto(`/hu/duna/kereses/?${new URLSearchParams({ q: longQuery })}`);
  await expect(page.locator("#search-feedback")).toContainText(longQuery);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
});

test("the vessel page sends the corrected field values with the claim", async ({
  page,
}) => {
  let payload: Record<string, unknown> | undefined;
  await page.route("**/api/v1/feedback", async (route) => {
    payload = route.request().postDataJSON();
    await route.fulfill({ status: 201, json: { id: 1, status: "new" } });
  });
  await page.goto("/hu/hajos/browser-test-vessel/");
  await expect(page.locator("#claim-length")).toHaveValue("85.50");
  await page.locator("#correction-body").fill("A hossz rossz");
  await page.locator("#claim-length").fill("91.25");
  await page.locator("#send-correction").click();
  await expect(page.locator("#correction-status")).toContainText("rögzítettük");
  expect(payload).toMatchObject({
    subject: "data_correction",
    category: "data_correction",
    body: "A hossz rossz",
    claimed_values: { length_m: "91.25" },
  });
  expect(typeof payload?.vessel_id).toBe("number");
});

test("empty search can submit an unlinked correction and preserves failures", async ({
  page,
}) => {
  let payload: unknown;
  await page.route("**/api/v1/feedback", async (route) => {
    payload = route.request().postDataJSON();
    expect(await route.request().headerValue("referer")).toBeNull();
    await route.fulfill({ status: 201, json: { id: 1, status: "new" } });
  });
  await page.goto("/hu/duna/kereses/?q=no-such-vessel");
  await expect(page.locator("#search-empty-actions")).toBeVisible();
  const body = page.locator("#search-correction-body");
  const form = page.locator("#search-correction-form");
  await body.fill("Hiányzik a Duna hajó");
  await form.getByRole("button").click();
  await expect(page.locator("#search-correction-status")).toContainText(
    "rögzítettük",
  );
  expect(payload).toEqual({
    vessel_id: null,
    subject: "data_correction",
    category: "data_correction",
    body: "Hiányzik a Duna hajó",
  });
  await expect(body).toHaveValue("");
  await page.unroute("**/api/v1/feedback");
  await page.route("**/api/v1/feedback", (route) =>
    route.fulfill({ status: 429 }),
  );
  await body.fill("Még egy hajó");
  await form.getByRole("button").click();
  await expect(page.locator("#search-correction-status")).toContainText(
    "Túl sok",
  );
  await expect(body).toHaveValue("Még egy hajó");
});

test("a vessel without a name translation does not hide other results", async ({
  page,
}) => {
  await page.route(/\/api\/v1\/search\?/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    body.data.push({
      ...body.data[0],
      id: 999,
      slug: "without-name",
      name: "WITHOUT NAME",
      name_language: "fr",
      name_fallback: true,
      available_languages: [],
    });
    await route.fulfill({ response, json: body });
  });
  await page.goto("/hu/duna/kereses/?q=DUNA");
  await expect(page.locator("#search-results a")).toHaveText("DUNA TEST");
  await expect(page.locator("#search-results")).toContainText(
    "WITHOUT NAME · Más nyelven: FR · Adatlap nem érhető el: nincs név támogatott nyelven.",
  );
  await expect(page.locator("#search-results span[lang=fr]")).toHaveText(
    "WITHOUT NAME",
  );
  await expect(page.locator("#search-feedback")).toHaveText("Találatok: 2.");
});

test("a catalogue vessel without a name translation preserves other results and paging", async ({
  page,
}) => {
  let firstVessel: Record<string, unknown> | undefined;
  await page.route(/\/api\/v1\/vessels\?/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    const pageNumber = Number(
      new URL(route.request().url()).searchParams.get("page") ?? 1,
    );
    if (pageNumber === 1) firstVessel = body.data[0];
    if (!firstVessel) throw new Error("Missing seeded catalogue vessel");
    const unnamed = {
      ...firstVessel,
      id: 999,
      slug: "without-name",
      name: "WITHOUT NAME",
      name_language: null,
      name_fallback: true,
      available_languages: [],
    };
    if (pageNumber === 1) {
      body.data.push(unnamed);
      body.meta.has_more = true;
    } else {
      body.data = [unnamed];
      body.meta.has_more = false;
    }
    await route.fulfill({ response, json: body });
  });
  await page.goto("/hu/duna/hajok/?q=87654321");
  const unnamed = page
    .locator("#results tr")
    .filter({ hasText: "WITHOUT NAME" });
  await expect(unnamed.locator("td").first()).toHaveText(
    "WITHOUT NAME · Nincs fordítás · Adatlap nem érhető el: nincs név támogatott nyelven.",
  );
  await expect(unnamed.locator("a")).toHaveCount(0);
  await expect(page.locator("#results a")).toHaveText("DUNA TEST");
  await expect(page.locator("#page-label")).toHaveText("Oldal 1");
  await expect(page.locator("#feedback")).toBeHidden();
  await page.locator("#next").click();
  await expect(page.locator("#page-label")).toHaveText("Oldal 2");
  await expect(page.locator("#results tr")).toHaveCount(1);
  await expect(page.locator("#results a")).toHaveCount(0);
  await expect(page.locator("#previous")).toBeEnabled();
  await expect(page.locator("#next")).toBeDisabled();
});

test("catalogue and search links follow the name fallback language", async ({
  page,
}) => {
  for (const [endpoint, path, selector] of [
    ["vessels", "/de/duna/hajok/?q=87654321", "#results"],
    ["search", "/de/duna/kereses/?q=87654321", "#search-results"],
  ] as const) {
    await page.route(
      (url) => url.pathname === `/api/v1/${endpoint}`,
      async (route) => {
        const response = await route.fetch();
        const body = await response.json();
        body.data[0].available_languages = ["hu", "en"];
        body.data[0].name = "English name";
        body.data[0].name_language = "en";
        body.data[0].name_fallback = true;
        await route.fulfill({ response, json: body });
      },
    );
    await page.goto(path);
    await expect(page.locator(`${selector} a`).first()).toHaveAttribute(
      "href",
      /^\/en\/hajos\/browser-test-vessel\//,
    );
    await expect(page.locator(`${selector} a`).first()).toHaveText(
      "English name",
    );
    await expect(page.locator(`${selector} a`).first()).toHaveAttribute(
      "lang",
      "en",
    );
    await expect(
      page.locator(`${selector} tr`).first().locator("td").first(),
    ).toContainText("Andere Sprache: EN");
    await page.unrouteAll();
  }
});

test("the port list preserves waterway, shows fallbacks and paginates", async ({
  page,
}) => {
  await page.goto("/de/duna/kereses/?q=no-such-vessel");
  await page.locator("#search-empty-actions a").last().click();
  await expect(page).toHaveURL(/\/de\/kikotok\/\?area=duna$/);
  await expect(page.locator("#ports-results li")).toHaveCount(50);
  await expect(page.locator("#ports-results li").first()).toContainText(
    "Andere Sprache: HU",
  );
  await expect(
    page.locator("#ports-results li").first().locator("strong span"),
  ).toHaveAttribute("lang", "hu");
  await expect(page.locator("#ports-feedback")).toHaveText(
    "50 Orte auf dieser Seite.",
  );
  await expect(page.locator("#ports-results li").first()).toContainText(
    "Inaktiv",
  );
  const englishFallback = page
    .locator("#ports-results li")
    .filter({ hasText: "English port two" });
  await expect(englishFallback).toContainText("Andere Sprache: EN");
  await expect(englishFallback.locator("a")).toHaveAttribute(
    "href",
    /^\/en\/kikotok\/p-\d+\/\?ports_list=/,
  );
  const firstPort = page.locator("#ports-results li").first().locator("a");
  await expect(firstPort).toHaveAttribute(
    "href",
    /^\/hu\/kikotok\/p-\d+\/\?ports_list=/,
  );
  const firstPortPath = await firstPort.getAttribute("href");
  await firstPort.click();
  await expect(page.locator("h1")).toHaveText("Duna port BROWSER-PORT-1");
  await expect(page.locator("link[rel=canonical]")).toHaveAttribute(
    "href",
    new RegExp(`${firstPortPath!.split("?")[0]}$`),
  );
  await expect(page.locator('link[hreflang="de"]')).toHaveCount(0);
  await expect(page.locator(".back-link")).toHaveAttribute(
    "href",
    "/de/kikotok/?area=duna",
  );
  await page.goBack();
  await expect(page.locator("#ports-results li")).toHaveCount(50);
  await page.locator("#ports-next").click();
  await expect(page.locator("#ports-results li")).toHaveCount(1);
  await expect(page.locator("#ports-page")).toHaveText("Seite 2");
  await page.locator("#ports-previous").click();
  await expect(page.locator("#ports-results li")).toHaveCount(50);
  await page.locator('[data-ports-area="balaton"]').click();
  await expect(page.locator("#ports-results li")).toHaveCount(1);
  await expect(page.locator("#ports-results")).toContainText(
    "Balaton <marina>",
  );
  await expect(page.locator("#ports-results")).toContainText("Marina");
  await expect(page.locator("#ports-results img")).toHaveCount(0);
  await expect(page.locator("#ports-pagination")).toBeHidden();
  await page.locator('[data-ports-language][lang="en"]').click();
  await expect(page).toHaveURL(/\/en\/kikotok\/\?area=balaton$/);
  await expect(page.locator("#ports-results")).toContainText(
    "Other language: HU",
  );
  await page.locator("#ports-results a").first().click();
  await expect(page.locator("#port-operators-status")).toContainText(
    "nincs nyilvántartott",
  );
});

test("port detail search uses the port's waterway", async ({ page }) => {
  for (const [area, query, result] of [
    ["duna", "87654321", "DUNA TEST"],
    ["balaton", "BALATON", "OTHER BALATON"],
  ] as const) {
    await page.goto(`/hu/kikotok/?area=${area}`);
    const port = page.locator("#ports-results a").first();
    await expect(port).toBeVisible();
    await port.click();
    await page.getByRole("search").getByRole("searchbox").fill(query);
    await page.getByRole("search").getByRole("button").click();
    await expect(page).toHaveURL(
      new RegExp(`/hu/${area}/kereses/\\?q=${query}$`),
    );
    await expect(page.locator("#search-results")).toContainText(result);
  }
});

test("vessel home port links to the available translated detail", async ({
  page,
}) => {
  await page.goto("/de/hajos/browser-test-vessel/");
  const link = page
    .locator(".detail-panel a")
    .filter({ hasText: "Duna port BROWSER-PORT-1" })
    .first();
  await expect(
    page
      .locator(".detail-panel a")
      .filter({ hasText: "Duna port BROWSER-PORT-1" }),
  ).toHaveCount(2);
  await expect(link).toHaveAttribute("href", /^\/hu\/kikotok\/p-\d+\/$/);
  await expect(link).toHaveAttribute("hreflang", "hu");
  await link.click();
  await expect(page.locator("h1")).toHaveText("Duna port BROWSER-PORT-1");
  await expect(page.locator("#port-operators-results li")).toHaveCount(1);
  await expect(page.locator("#port-operators-results")).toContainText(
    "Browser test operator",
  );
  await expect(page.locator("#port-operators-results")).toContainText(
    "Hazai kikötő, Célkikötő",
  );
  await expect(page.locator("#port-operators")).toContainText(
    "ez nem tényleges kikötői forgalom",
  );
  await expect(page.locator("#port-vessels-results")).toContainText(
    "DUNA TEST",
  );
  await expect(page.locator("#port-vessels-results")).toContainText(
    "Hazai kikötő, Célkikötő",
  );
  await expect(page.locator("#port-vessels")).toContainText(
    "ez nem tényleges kikötői forgalom",
  );
  const lockLink = page.getByRole("link", { name: "Böngészős zsilip" });
  await expect(lockLink).toHaveAttribute("href", /^\/hu\/zsilipek\/z-\d+\/$/);
  await lockLink.click();
  await expect(page.locator("h1")).toHaveText("Böngészős zsilip");
  await expect(page.locator("main")).toContainText("Kamrák száma");
  await expect(page.locator("main")).toContainText("nem szerepel");
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute(
    "href",
    /\/hu\/zsilipek\/z-\d+\/$/,
  );
  await page.getByRole("search").getByRole("searchbox").fill("87654321");
  await page.getByRole("search").getByRole("button").click();
  await expect(page).toHaveURL(/\/hu\/duna\/kereses\/\?q=87654321$/);
  await expect(page.locator("#search-results")).toContainText("DUNA TEST");
});

test("port vessel pagination, untrusted names, and identity errors", async ({
  page,
}) => {
  let failSecondPage = true;
  await page.route(/\/api\/v1\/ports\/\d+\/vessels\?/, async (route) => {
    const currentPage = Number(
      new URL(route.request().url()).searchParams.get("page"),
    );
    if (currentPage === 2 && failSecondPage) {
      failSecondPage = false;
      await route.fulfill({ status: 503, body: "unavailable" });
      return;
    }
    const response = await route.fetch();
    const body = await response.json();
    body.data = [
      {
        id: currentPage,
        slug: "ship",
        operating_area: "duna",
        name: currentPage === 1 ? "<img src=x>" : "Second vessel",
        name_language: "en",
        name_fallback: true,
        relations: ["home"],
      },
    ];
    body.meta = {
      ...body.meta,
      page: currentPage,
      has_more: currentPage === 1,
      total: 2,
    };
    await route.fulfill({ response, json: body });
  });
  await page.goto("/hu/hajos/browser-test-vessel/");
  await page
    .locator(".detail-panel a")
    .filter({ hasText: "Duna port BROWSER-PORT-1" })
    .first()
    .click();
  await expect(page.locator("#port-vessels-results")).toContainText(
    "<img src=x>",
  );
  await expect(page.locator("#port-vessels-results img")).toHaveCount(0);
  await expect(page.locator("#port-vessels-results")).toContainText(
    "Más nyelven: EN",
  );
  await page.locator("#port-vessels-next").click();
  await expect(page.locator("#port-vessels-status")).toContainText(
    "nem érhető el",
  );
  await expect(page.locator("#port-vessels-retry")).toBeVisible();
  await page.locator("#port-vessels-retry").click();
  await expect(page.locator("#port-vessels-results")).toContainText(
    "Second vessel",
  );
  await expect(page.locator("#port-vessels-retry")).toBeHidden();
  await page.locator("#port-vessels-previous").click();
  await expect(page.locator("#port-vessels-results")).toContainText(
    "<img src=x>",
  );
  await page.unrouteAll({ behavior: "wait" });
  await page.route(/\/api\/v1\/ports\/\d+\/vessels\?/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    body.port_code = "different-port";
    await route.fulfill({ response, json: body });
  });
  await page.reload();
  await expect(page.locator("#port-vessels-status")).toContainText(
    "nem érhető el",
  );
  await expect(page.locator("#port-vessels-results li")).toHaveCount(0);
  await page.unrouteAll({ behavior: "wait" });
  await page.route(/\/api\/v1\/ports\/\d+\/vessels\?/, (route) =>
    route.fulfill({ status: 503, body: "unavailable" }),
  );
  await page.reload();
  await expect(page.locator("#port-vessels-status")).toContainText(
    "nem érhető el",
  );
});

test("port operator pagination and API errors remain distinct", async ({
  page,
}) => {
  await page.route(/\/api\/v1\/ports\/\d+\/operators\?/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    const currentPage = Number(
      new URL(route.request().url()).searchParams.get("page"),
    );
    body.data = [
      {
        operator_id: currentPage,
        name: currentPage === 1 ? "<img src=x>" : "Second operator",
        name_language: "en",
        name_fallback: true,
        relations: ["home"],
      },
    ];
    body.meta = {
      ...body.meta,
      page: currentPage,
      has_more: currentPage === 1,
      total: 2,
    };
    await route.fulfill({ response, json: body });
  });
  await page.goto("/hu/hajos/browser-test-vessel/");
  await page
    .locator(".detail-panel a")
    .filter({ hasText: "Duna port BROWSER-PORT-1" })
    .first()
    .click();
  await expect(page.locator("#port-operators-results")).toContainText(
    "<img src=x>",
  );
  await expect(page.locator("#port-operators-results img")).toHaveCount(0);
  await expect(page.locator("#port-operators-results")).toContainText(
    "Más nyelven: EN",
  );
  await page.locator("#port-operators-next").click();
  await expect(page.locator("#port-operators-results")).toContainText(
    "Second operator",
  );
  await page.locator("#port-operators-previous").click();
  await expect(page.locator("#port-operators-results")).toContainText(
    "<img src=x>",
  );
  await page.unrouteAll({ behavior: "wait" });
  await page.route(/\/api\/v1\/ports\/\d+\/operators\?/, (route) =>
    route.fulfill({ status: 503, body: "unavailable" }),
  );
  await page.reload();
  await expect(page.locator("#port-operators-status")).toContainText(
    "nem érhető el",
  );
  await expect(page.locator("#port-operators-results li")).toHaveCount(0);
  await page.unrouteAll({ behavior: "wait" });
  await page.route(/\/api\/v1\/ports\/\d+\/operators\?/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    body.port_code = "different-port";
    await route.fulfill({ response, json: body });
  });
  await page.reload();
  await expect(page.locator("#port-operators-status")).toContainText(
    "nem érhető el",
  );
  await expect(page.locator("#port-operators-results li")).toHaveCount(0);
});

test("port list errors and empty pages are distinguishable", async ({
  page,
}) => {
  await page.goto("/hu/kikotok/?area=balaton&page=2");
  await expect(page.locator("#ports-feedback")).toContainText(
    "nincs nyilvántartott hely",
  );
  await expect(page.locator("#ports-previous")).toBeVisible();
  await page.route(/\/api\/v1\/ports\?/, (route) =>
    route.fulfill({ status: 503, body: "unavailable" }),
  );
  await page.goto("/hu/kikotok/?area=duna");
  await expect(page.locator("#ports-feedback")).toContainText("nem érhető el");
  await expect(page.locator("#ports-pagination")).toBeHidden();
  await page.goto("/hu/kikotok/?area=invalid");
  await expect(page.locator("#ports-feedback")).toContainText("nem érhető el");
});

test("long port names wrap on mobile", async ({ page }) => {
  await page.route(/\/api\/v1\/ports\?/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    body.data[0].name = "x".repeat(360);
    await route.fulfill({ response, json: body });
  });
  await page.goto("/hu/kikotok/?area=duna");
  await expect(page.locator("#ports-results li").first()).toContainText(
    "x".repeat(360),
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  const detailPath = await page
    .locator("#ports-results li a")
    .first()
    .getAttribute("href");
  await page.goto(detailPath!);
  await page.locator("h1").evaluate((heading) => {
    heading.textContent = "W".repeat(100);
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
});

test("the live list does not link records missing or changed since the build", async ({
  page,
}) => {
  await page.route(/\/api\/v1\/ports\?/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    const original = body.data[0];
    body.data = [
      original,
      { ...original, id: 999999, name: "New port" },
      { ...original, code: "reused-code", name: "Changed port" },
      {
        ...original,
        name: "New English translation",
        name_language: "en",
        available_languages: ["hu", "en"],
      },
    ];
    await route.fulfill({ response, json: body });
  });
  await page.goto("/en/kikotok/?area=duna");
  await expect(page.locator("#ports-results li")).toHaveCount(4);
  await expect(
    page.locator("#ports-results li").first().locator("a"),
  ).toHaveCount(1);
  for (const name of ["New port", "Changed port", "New English translation"]) {
    const item = page.locator("#ports-results li").filter({ hasText: name });
    await expect(item.locator("a")).toHaveCount(0);
    await expect(item).toContainText("Detail page unavailable.");
  }
});

test("the mobile pages have no detectable accessibility violations", async ({
  page,
}) => {
  for (const path of [
    "/hu/duna/hajok/",
    "/de/hajos/browser-test-vessel/",
    "/hu/duna/kereses/?q=87654321",
    "/hu/duna/kereses/?q=no-such-vessel",
    "/hu/kikotok/?area=balaton",
  ]) {
    await page.goto(path);
    if (path.includes("87654321"))
      await expect(page.locator("#search-results a")).toHaveText("DUNA TEST");
    if (path.includes("no-such-vessel"))
      await expect(
        page.locator("#search-empty-actions a").first(),
      ).toBeVisible();
    if (path.includes("kikotok"))
      await expect(page.locator("#ports-results li")).toHaveCount(1);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(results.violations).toEqual([]);
  }
});
