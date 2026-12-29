import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

async function openDynamicVessel(page: Page) {
  await page.route("**/vessel-paths.json", (route) =>
    route.fulfill({ json: [] }),
  );
  await page.goto("/hu/duna/hajok/?q=87654321");
  const link = page.locator("#results .vessel-name a").first();
  await expect(link).toHaveAttribute("href", /^\/hu\/hajoadatlap\/\?id=/);
  await link.click();
  await expect(page.locator("[data-detail] h1")).toHaveText("DUNA TEST");
  await expect(page.locator("[data-vessel-correction]")).toBeVisible();
  await page.locator("#open-correction").click();
}

/** **A MINIMAL ADATLAPON NINCS KIKOTO-LINK** (a 2026-12-13-i keres) ->
 * **a kikotoadatlapot a kikoto-katalguson keresztul nyitjuk meg** ->
 * **a `q` szures a kodra is illeszkedik** -> **a pontos nevre
 * kattintunk**. */
async function openPortFromCatalogue(page: Page, code: string) {
  await page.goto(`/hu/kikotok/?area=duna&q=${code}`);
  await page
    .getByRole("link", { name: `Duna port ${code}`, exact: true })
    .click();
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
        /^index, follow/,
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
  await expect(page).toHaveURL(/\/hu\/duna\/hajok\/$/);
  await expect(page.locator("html")).toHaveAttribute("lang", "hu");
  await expect(page.locator("[data-language-choices]")).toHaveCount(0);
});

test("the root URL always opens the Hungarian catalogue, not a language chooser", async ({
  browser,
  page,
}) => {
  await page.goto("/");
  const baseURL = new URL(page.url()).origin;
  const context = await browser.newContext({ baseURL, locale: "en-US" });
  try {
    await context.addCookies([
      { name: "site_lang", value: "de", url: baseURL },
    ]);
    const visitor = await context.newPage();
    await visitor.goto("/");
    await expect(visitor).toHaveURL(/\/hu\/duna\/hajok\/$/);
    await expect(visitor.locator("html")).toHaveAttribute("lang", "hu");
    await expect(visitor.locator("[data-language-choices]")).toHaveCount(0);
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
    await expect(visitor).toHaveURL(/\/hu\/duna\/hajok\/$/);
    await visitor
      .locator("nav.languages")
      .getByRole("link", { name: "DE" })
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
  // **A GYORSLINKEK MEGSZUNTENEK A KATALOGUS OLDALROL** (a
  // 2026-12-08-i keres) -> **a cikkek oldalra direkt megyunk**.
  await page.goto("/hu/cikkek/");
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
    /^index, follow/,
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
  await expect(page.locator("#articles-status")).toContainText(
    "Invalid page number.",
  );
  await expect(page.locator("#articles-results li")).toHaveCount(0);
  await page.getByRole("button", { name: "Return to the first page" }).click();
  await expect(page).toHaveURL(/\/en\/cikkek\/$/);
  await expect(page.locator("#articles-status")).not.toContainText(
    "Invalid page number.",
  );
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

test("the catalogue column headers set and indicate the sort order", async ({
  page,
}) => {
  await page.goto("/hu/duna/hajok/");
  await expect(page.locator('#filters select[name="sort"]')).toHaveCount(0);
  await expect(page.locator('#filters select[name="order"]')).toHaveCount(0);
  const nameHeader = page.locator('th:has(button[data-sort-key="name"])');
  const typeHeader = page.locator('th:has(button[data-sort-key="type"])');
  await expect(nameHeader).toHaveAttribute("aria-sort", "ascending");
  await expect(nameHeader.locator(".sort-indicator")).toHaveText("↑");
  await expect(typeHeader).toHaveAttribute("aria-sort", "none");
  await expect(typeHeader.locator(".sort-indicator")).toHaveText("↕");
  await expect(page.locator("thead button")).toHaveCount(4);
  await expect(
    page.locator('th:has(button[data-sort-key="identifier"])'),
  ).toHaveCount(0);
  await expect(
    page.locator('th:has(button[data-sort-key="country"])'),
  ).toHaveCount(0);
  const typeRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return (
      url.pathname === "/api/v1/vessels" &&
      url.searchParams.get("sort") === "type"
    );
  });
  await typeHeader.locator("button").click();
  const request = await typeRequest;
  expect(new URL(request.url()).searchParams.get("order")).toBe("asc");
  await expect(typeHeader).toHaveAttribute("aria-sort", "ascending");
  await expect(typeHeader.locator(".sort-indicator")).toHaveText("↑");
  await expect(nameHeader).toHaveAttribute("aria-sort", "none");
  await expect(nameHeader.locator(".sort-indicator")).toHaveText("↕");
  expect(new URL(page.url()).searchParams.get("sort")).toBe("type");
  expect(new URL(page.url()).searchParams.get("order")).toBe("asc");
  const descRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return (
      url.pathname === "/api/v1/vessels" &&
      url.searchParams.get("sort") === "type" &&
      url.searchParams.get("order") === "desc"
    );
  });
  await typeHeader.locator("button").click();
  await descRequest;
  await expect(typeHeader).toHaveAttribute("aria-sort", "descending");
  await expect(typeHeader.locator(".sort-indicator")).toHaveText("↓");
  await page.locator('#filters input[name="q"]').fill("DUNA");
  const searchRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return (
      url.pathname === "/api/v1/vessels" && url.searchParams.get("q") === "DUNA"
    );
  });
  await page.locator('#filters button[type="submit"]').click();
  const search = await searchRequest;
  expect(new URL(search.url()).searchParams.get("sort")).toBe("type");
  expect(new URL(search.url()).searchParams.get("order")).toBe("desc");
  const nameRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return (
      url.pathname === "/api/v1/vessels" &&
      url.searchParams.get("sort") === "name"
    );
  });
  await nameHeader.locator("button").click();
  const nameSort = await nameRequest;
  expect(new URL(nameSort.url()).searchParams.get("order")).toBe("asc");
  await expect(nameHeader).toHaveAttribute("aria-sort", "ascending");
  await expect(nameHeader.locator(".sort-indicator")).toHaveText("↑");
  expect(new URL(page.url()).searchParams.get("sort")).toBe("name");
  expect(new URL(page.url()).searchParams.get("order")).toBe("asc");
  expect(new URL(page.url()).searchParams.get("q")).toBe("DUNA");
});

test("the catalogue filters and opens the vessel detail", async ({ page }) => {
  await page.goto("/hu/duna/hajok/");
  await expect(page.locator("#results")).toContainText("DUNA TEST");
  await page.locator('#filters input[name="q"]').fill("NO SUCH VESSEL");
  await page.locator('#filters button[type="submit"]').click();
  await expect(page.locator("#results a")).toHaveCount(0);
  await expect(page.locator("#empty")).toBeVisible();
  await expect(page.locator("#feedback")).toBeHidden();
  await page.locator('#filters input[name="q"]').fill("DUNA TEST");
  await page.locator('#filters button[type="submit"]').click();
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
  await page.locator('#filters button[type="submit"]').click();
  expect((await response).ok()).toBe(true);
  expect(new URL(page.url()).searchParams.get("type")).toBe(code);
});

test("the five-page pagination shows every page on the first page", async ({
  page,
}) => {
  await page.route(
    (url) => url.pathname === "/api/v1/vessels",
    async (route) => {
      const url = new URL(route.request().url());
      const requestedPage = Number(url.searchParams.get("page") ?? "1");
      const response = await route.fetch();
      const body = await response.json();
      body.meta.page = requestedPage;
      body.meta.per_page = 50;
      body.meta.total = 235;
      body.meta.has_more = requestedPage < 5;
      await route.fulfill({ response, json: body });
    },
  );
  await page.goto("/hu/duna/hajok/?page=1");
  await expect(page.locator("#next-pages [data-page]")).toHaveText([
    "2",
    "3",
    "4",
    "5",
  ]);
  await page.getByRole("button", { name: "Oldal 5" }).click();
  await expect(page.locator("#page-label")).toHaveText("Oldal 5");
  await expect(page.locator("#previous-pages [data-page]")).toHaveText([
    "1",
    "2",
    "3",
    "4",
  ]);
  await expect(page.locator("#next-pages [data-page]")).toHaveCount(0);
  await expect(page.locator("#next")).toBeDisabled();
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
  await page.locator('#filters button[type="submit"]').click();
  await expect(page.locator("#results a")).toHaveCount(1);
  await expect(page.locator("#results")).toContainText("DUNA TEST");
  await page.locator('#filters input[name="q"]').fill("REG-EXACT");
  await page.locator('#filters button[type="submit"]').click();
  await expect(page.locator("#results a")).toHaveCount(0);
  await expect(page.locator("#empty")).toBeVisible();
  // **A CELKIKOTO UN/LOCODE-JA NEM SZURO** (a 2026-12-19-i DB-tisztitas
  // -> `destination_port_id` torolve) -> **a nev-szures az operatorral
  // kombinalva megmarad**.
  await page.locator('#filters input[name="q"]').fill("DUNA TEST");
  await page.locator('#filters button[type="submit"]').click();
  await expect(page.locator("#results a")).toHaveCount(1);
  await expect(page.locator("#results")).toContainText("DUNA TEST");
});

test("Balaton pages are not published", async ({ request }) => {
  for (const path of [
    "/hu/balaton/hajok/",
    "/hu/balaton/kereses/",
    "/hu/hajos/balaton-registry-vessel/",
  ]) {
    expect((await request.get(path)).status()).toBe(404);
  }
});

test("the Balaton area is not published by the public API", async ({
  page,
  request,
}) => {
  // **A STATIKUS OLDAL NEM PROXYPEL A `/api`-t** -> **a `request`
  // fixture a statikus szerverre menne** -> **a hívott API-címet a
  // oldal `data-api-base` attribútuma adja** (a `PUBLIC_API_BASE_URL`).
  await page.goto("/hu/duna/hajok/");
  const apiBase = await page.locator("#catalog").getAttribute("data-api-base");
  expect(apiBase).toBeTruthy();
  // **A BALATONI KATALÓGUS NEM LÉTEZIK** (a `funkcio-leiras` §1:
  // "nincs balatoni katalógus, balatoni szűrő vagy balatoni
  // adatlap") -> **a `balaton` terület 422**.
  const balaton = await request.get(`${apiBase}/api/v1/vessels?area=balaton`);
  expect(balaton.status()).toBe(422);
  // **A BALATONI HAJÓ NEM A DUNA KATALÓGUSBAN VAN** -> **a
  // `operating_area` minden sorban `duna`**.
  const catalog = await request.get(`${apiBase}/api/v1/vessels?area=duna`);
  expect(catalog.ok()).toBeTruthy();
  const body = await catalog.json();
  expect(
    body.data.filter(
      (vessel: { operating_area: string }) => vessel.operating_area !== "duna",
    ),
  ).toEqual([]);
  // **A KERESŐ SEM SZIVÁROGTATJA A BALATONI TALÁLATOT** -> **a
  // `meta` nem tartalmaz terület-hintet**.
  const search = await request.get(
    `${apiBase}/api/v1/search?q=REGISTRY&area=duna`,
  );
  expect(search.ok()).toBeTruthy();
  const searchBody = await search.json();
  expect(searchBody.meta).not.toHaveProperty("area_hint");
  expect(
    searchBody.data.filter(
      (vessel: { operating_area: string }) => vessel.operating_area !== "duna",
    ),
  ).toEqual([]);
});

test("vessel type pages lead to an exact catalogue filter", async ({
  page,
}) => {
  // **A GYORSLINKEK MEGSZUNTENEK A KATALOGUS OLDALROL** -> **a
  // hajotipusok oldalra direkt megyunk**.
  await page.goto("/hu/hajotipusok/");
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
  // **A HERO A MEGJELENITESI KATEGORIAT MUTATJA** -> **a link a
  // katalogus kategori szurojere mutat** -> **a pontos AIS-tipus
  // linkje a MUSZAKI ADATOKBAN van** (a "AIS hajotipus" sor).
  const categoryLink = page.locator("main .vessel-traits a");
  await expect(categoryLink).toHaveCount(1);
  await expect(categoryLink).toHaveAttribute("href", /category=/);
  const typeLink = page.locator('main a[href*="/hajotipusok/"]');
  await expect(typeLink).toHaveCount(1);
  const text = await typeLink.textContent();
  await typeLink.click();
  await expect(page.locator("h1")).toHaveText(text!.split(" (")[0]!);
});

test("operator directory links to the Danube catalogue", async ({ page }) => {
  // **A GYORSLINKEK MEGSZUNTENEK A KATALOGUS OLDALROL** -> **az
  // uzemeltetok oldalra direkt megyunk**.
  await page.goto("/hu/uzemeltetok/");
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
  await expect(
    page
      .locator("main > section > ul > li")
      .filter({ hasText: "Browser test operator" })
      .getByRole("link", { name: "Hajók a katalógusban: Balaton" }),
  ).toHaveCount(0);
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

test("vessel operator links to the operator fleet page", async ({ page }) => {
  await page.goto("/hu/hajos/browser-test-vessel/");
  // **A HERO ES A MUSZAKI CSOPORT IS AZ UZEMELTETO OLDALARA LINKEL** ->
  // **két link van a lapon** -> **mindketto ugyanarra a flottara
  // mutat** -> **a hero linkjere kattintunk** -> **a flotta oldalrol
  // a szurt katalogusra jutunk**.
  const heroLink = page.locator('.vessel-hero a[href*="/uzemeltetok/"]');
  const technicalLink = page.locator(
    '.vessel-technical a[href*="/uzemeltetok/"]',
  );
  await expect(heroLink).toHaveCount(1);
  await expect(technicalLink).toHaveCount(1);
  const href = await heroLink.getAttribute("href");
  await expect(technicalLink).toHaveAttribute("href", href!);
  const operatorId = new URL(href!, page.url()).pathname.match(
    /\/uzemeltetok\/(\d+)\/$/,
  )?.[1];
  expect(operatorId).toBeTruthy();
  await heroLink.click();
  await expect(page).toHaveURL(new RegExp(`/hu/uzemeltetok/${operatorId}/$`));
  const dunaFleet = page.locator('[data-fleet-area="duna"]');
  const catalogLink = dunaFleet.getByRole("link", {
    name: "Hajók a katalógusban",
  });
  await expect(catalogLink).toHaveAttribute(
    "href",
    `/hu/duna/hajok/?operator=${operatorId}`,
  );
  await catalogLink.click();
  await expect(page.locator('#filters select[name="operator"]')).toHaveValue(
    operatorId!,
  );
  await expect(page.locator("#results")).toContainText("DUNA TEST");
});

test("river section pages lead to the unfiltered catalogue", async ({
  page,
}) => {
  // **A GYORSLINKEK MEGSZUNTENEK A KATALOGUS OLDALROL** -> **a
  // folyoszakaszok oldalra direkt megyunk**.
  await page.goto("/hu/szakaszok/");
  await page.getByRole("link", { name: "Budapest - Csepel" }).click();
  await expect(page.locator("h1")).toHaveText("Budapest - Csepel");
  await expect(page.locator("main")).toContainText(
    "nem aktuális hajózási tájékoztatás",
  );
  await page.getByRole("link", { name: "Hajókatalógus" }).click();
  await expect(page).toHaveURL(/\/hu\/duna\/hajok\/$/);
  await expect(page.locator("#results")).toContainText("DUNA TEST");
  await expect(page.locator("#results")).toContainText("ENGLISH ONLY");
});

test("river section pages are accessible on mobile", async ({ page }) => {
  await page.goto("/hu/szakaszok/");
  const sectionUrl = await page
    .getByRole("link", { name: "Budapest - Csepel" })
    .getAttribute("href");
  expect(sectionUrl).toBeTruthy();
  for (const path of ["/hu/szakaszok/", sectionUrl!]) {
    await page.goto(path);
    await expect(page.locator(".site-header").getByRole("search")).toHaveCount(
      0,
    );
    await expect(page.locator(".site-header__banner")).toHaveCount(1);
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

test("river section pages rely on the dedicated search page", async ({
  page,
}) => {
  await page.goto("/hu/szakaszok/");
  const sectionUrl = await page
    .getByRole("link", { name: "Budapest - Csepel" })
    .getAttribute("href");
  expect(sectionUrl).toBeTruthy();
  for (const path of ["/hu/szakaszok/", sectionUrl!]) {
    await page.goto(path);
    await expect(page.locator(".site-header").getByRole("search")).toHaveCount(
      0,
    );
  }
  await page.goto("/hu/duna/kereses/");
  await page.getByRole("search").getByRole("searchbox").fill("87654321");
  await page.getByRole("search").getByRole("button").click();
  await expect(page).toHaveURL(/\/hu\/duna\/kereses\/\?q=87654321$/);
  await expect(page.locator("#search-results")).toContainText("DUNA TEST");
});

test("the catalogue has no advanced filter group", async ({ page }) => {
  await page.goto("/hu/duna/hajok/");
  await expect(page.locator("#advanced-filters")).toHaveCount(0);
  await expect(page.locator('#filters select[name="status"]')).toHaveCount(0);
  await expect(
    page.locator('#filters select[name="verification"]'),
  ).toHaveCount(0);
  await expect(page.locator('#filters select[name="moving"]')).toHaveCount(0);
  await expect(page.locator("#filters")).not.toContainText("További szűrők");
});

test("legacy section links show a notice and keep other filters", async ({
  page,
}) => {
  const apiRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return url.pathname === "/api/v1/vessels";
  });
  await page.goto("/hu/duna/hajok/?section=1&page=2&q=DUNA");
  const request = await apiRequest;
  expect(new URL(request.url()).searchParams.has("section")).toBe(false);
  expect(new URL(request.url()).searchParams.get("page")).toBe("1");
  expect(new URL(request.url()).searchParams.get("q")).toBe("DUNA");
  await expect(page).toHaveURL(/\/hu\/duna\/hajok\/\?q=DUNA$/);
  await expect(page.locator("#legacy-section-notice")).toContainText(
    "A szakasz szerinti szűrés megszűnt",
  );
  await expect(page.locator('#filters select[name="section"]')).toHaveCount(0);
  await expect(page.locator('#filters select[name="basin"]')).toHaveCount(0);
  await expect(page.locator("#results")).toContainText("DUNA TEST");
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

test("both vessel views show the flag, active identifiers and history", async ({
  page,
}) => {
  await page.goto("/hu/hajos/browser-test-vessel/");
  const id = await page
    .locator("[data-vessel-id]")
    .getAttribute("data-vessel-id");
  expect(id).toMatch(/^\d+$/);
  for (const path of [null, `/hu/hajoadatlap/?id=${id}`]) {
    if (path) await page.goto(path);
    const hero = page.locator(".vessel-hero");
    await expect(hero.getByRole("img", { name: "Magyarország" })).toBeVisible();
    await expect(hero.locator(".vessel-identifiers dt")).toHaveText([
      "ENI",
      "MMSI",
      "Hívójel",
      "Nemzeti lajstromszám",
    ]);
    await expect(hero.locator(".vessel-identifiers dd")).toHaveText([
      "87654321",
      "243070891",
      "BRT1234",
      "REG-EXACT-123",
    ]);
    await expect(page.locator(".vessel-history p")).toHaveText([
      "A teszthajó első útja.",
      "A következő időszak.",
    ]);
    await expect(
      page.getByRole("heading", {
        name: /Adatforrások|Források és azonosítók/,
      }),
    ).toHaveCount(0);
  }
});

test("the detail groups all technical rows without hiding them", async ({
  page,
}) => {
  await page.goto("/hu/hajos/browser-test-vessel/");
  // **A FRISSESSFIGYELMEZTETES KIESIK A FELULETRROL** (a 2026-12-13-i
  // keres) -> **a bizonyossag sor (`.vessel-meta`) maga is megszunt**
  // -> **a figyelmeztetes sehol sem lehet a lapon**.
  await expect(page.locator(".vessel-meta")).toHaveCount(0);
  await expect(page.locator("main")).not.toContainText(
    "Az eltárolt szint eltér",
  );
  const technical = page.locator(".vessel-technical");
  await expect(technical.locator("h3")).toHaveText([
    "Méretek",
    "Hajtás és kapacitás",
    "Építés és besorolás",
  ]);
  await expect(technical.locator("details")).toHaveCount(0);
  // **AZ ERTEKEK** -> **az epult eve, az uzemelteto neve, a motor
  // leirasa, a befogado kepeseg a fovel**.
  await expect(technical).toContainText("1985");
  await expect(technical).toContainText("Browser test operator");
  await expect(technical).toContainText("2x1544 LE");
  await expect(technical).toContainText("190 fő");
});

test("the detail shows known draught references without caveats or destination fields", async ({
  page,
}) => {
  await page.goto("/hu/hajos/browser-test-vessel/");
  const technical = page.locator(".vessel-technical");
  await expect(technical).toContainText("2,50 m");
  await expect(technical).toContainText("RNW");
  await expect(technical).not.toContainText("Mérési referencia nincs megadva");
  await expect(technical).not.toContainText(
    "Az AIS-forrású méret konvojméretet is jelenthet.",
  );
  // **A VARHATO ERKEZES NEM JELENIK MEG A HAJOADATLAPON** (a
  // 2026-12-08-i keres) -> **a "Várható érkezés" cimke sehol sem
  // lehet a nyilvanos adatlapon**.
  await expect(page.locator("dt", { hasText: "Várható érkezés" })).toHaveCount(
    0,
  );
  await expect(page.locator("dt", { hasText: "Célállomás" })).toHaveCount(0);
  await expect(page.locator("dt", { hasText: "Célkikötő" })).toHaveCount(0);
  // **A NEM KERT BLOKKOK** -> **a zsilip, a kikotoi kapcsolat, a forras
  // es az uzemelteto orszaga sem jelenik meg a minimal lapon**.
  await expect(page.locator("main")).not.toContainText("Böngészős zsilip");
  await page.goto("/de/hajos/browser-test-vessel/");
  const german = page.locator("main");
  await expect(german.locator(".vessel-technical")).toContainText("RNW");
  await expect(german).not.toContainText(
    "Eine aus AIS stammende Abmessung kann sich auf einen Schiffsverband beziehen.",
  );
  await expect(german).not.toContainText("Land des Betreibers");
  await expect(german).not.toContainText("Deutschland (DE)");
  await expect(german).not.toContainText("Ungarn (HU)");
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
  await openDynamicVessel(page);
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
  await openDynamicVessel(page);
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
  await openDynamicVessel(page);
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
          vessel.vessel_category_name = missing ? "SHIP" : "Ship";
          vessel.vessel_category_name_language = missing ? null : "en";
          vessel.vessel_category_name_fallback = true;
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
    // **A TIPUS OSZLOP A 2.** (a katalogusban es a keresoben is) ->
    // **az Operator a 4.**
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
  await page.goto("/hu/duna/kereses/");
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
  await expect(
    page.getByRole("link", { name: "Balaton", exact: true }),
  ).toHaveCount(0);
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
    for (const area of ["duna"]) {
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
  await page.locator("#search-empty-actions a").first().focus();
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

test("both vessel views submit a single text suggestion for the correct vessel", async ({
  page,
}) => {
  const payloads: Record<string, unknown>[] = [];
  await page.route("**/api/v1/feedback", async (route) => {
    payloads.push(route.request().postDataJSON());
    await route.fulfill({ status: 201, json: { id: 1, status: "new" } });
  });
  await page.goto("/hu/hajos/browser-test-vessel/");
  const id = Number(
    await page.locator("[data-vessel-id]").getAttribute("data-vessel-id"),
  );
  for (const path of [
    "/hu/hajos/browser-test-vessel/",
    `/hu/hajoadatlap/?id=${id}`,
  ]) {
    await page.goto(path);
    const toggle = page.locator("#open-correction");
    const form = page.locator("#correction-form");
    await expect(toggle).toBeVisible();
    await expect(form).toBeHidden();
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await toggle.focus();
    await page.keyboard.press("Enter");
    await expect(form).toBeVisible();
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    await expect(form.locator("textarea")).toHaveCount(1);
    await expect(form.locator("input")).toHaveCount(0);
    await expect(page.locator("#correction-body")).toBeFocused();
    await page.locator("#correction-body").fill("A hossz 91 méter.");
    await page.locator("#send-correction").click();
    await expect(page.locator("#correction-status")).toContainText(
      "rögzítettük",
    );
    await toggle.click();
    await expect(form).toBeHidden();
  }
  expect(payloads).toEqual(
    Array(2).fill({
      vessel_id: id,
      subject: "data_correction",
      category: "data_correction",
      body: "A hossz 91 méter.",
    }),
  );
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
  await expect(page.locator("#search-results a").first()).toHaveText(
    "DUNA TEST",
  );
  await expect(page.locator("#search-results")).toContainText(
    "WITHOUT NAME · Más nyelven: FR",
  );
  await expect(page.locator("#search-results a[lang=fr]")).toHaveText(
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
    "WITHOUT NAME · Nincs fordítás",
  );
  await expect(unnamed.locator("a")).toHaveAttribute(
    "href",
    "/hu/hajoadatlap/?id=999",
  );
  await expect(page.locator("#results a").first()).toHaveText("DUNA TEST");
  await expect(page.locator("#page-label")).toHaveText("Oldal 1");
  await expect(page.locator("#feedback")).toBeHidden();
  await page.locator("#next").click();
  await expect(page.locator("#page-label")).toHaveText("Oldal 2");
  await expect(page.locator("#results tr")).toHaveCount(1);
  await expect(page.locator("#results a")).toHaveCount(1);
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
  await expect(page.locator('[data-ports-area="balaton"]')).toHaveCount(0);
});

test("port detail pages have no header search", async ({ page }) => {
  for (const area of ["duna"]) {
    await page.goto(`/hu/kikotok/?area=${area}`);
    const port = page.locator("#ports-results a").first();
    await expect(port).toBeVisible();
    await port.click();
    await expect(page.locator(".site-header").getByRole("search")).toHaveCount(
      0,
    );
    await expect(page.locator(".site-header__banner")).toHaveCount(1);
  }
});

test("port detail shows the translated vessel and operator connections", async ({
  page,
}) => {
  // **A MINIMAL ADATLAPON NINCS KIKOTO-LINK** (a 2026-12-13-i keres) ->
  // **a kikotoadatlap a kikoto-katalgusrol nyilik** -> **a
  // celkikoto-relacio a `destination_port_id` torlese utan megszunt**
  // -> **minden kapcsolat a honos kikoto**.
  await page.goto("/de/hajos/browser-test-vessel/");
  await expect(
    page.locator(".detail-panel a").filter({ hasText: "Duna port" }),
  ).toHaveCount(0);
  await openPortFromCatalogue(page, "BROWSER-PORT-1");
  await expect(page.locator("h1")).toHaveText("Duna port BROWSER-PORT-1");
  await expect(page.locator("#port-operators-results li")).toHaveCount(1);
  await expect(page.locator("#port-operators-results")).toContainText(
    "Browser test operator",
  );
  await expect(page.locator("#port-operators-results")).toContainText(
    "Hazai kikötő",
  );
  await expect(page.locator("#port-operators-results")).not.toContainText(
    "Célkikötő",
  );
  await expect(page.locator("#port-operators")).toContainText(
    "ez nem tényleges kikötői forgalom",
  );
  await expect(page.locator("#port-vessels-results")).toContainText(
    "DUNA TEST",
  );
  await expect(page.locator("#port-vessels-results")).toContainText(
    "Hazai kikötő",
  );
  await expect(page.locator("#port-vessels-results")).not.toContainText(
    "Célkikötő",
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
  await expect(page.locator(".site-header").getByRole("search")).toHaveCount(0);
  await expect(page.locator(".site-header__banner")).toHaveCount(1);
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
  await openPortFromCatalogue(page, "BROWSER-PORT-1");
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
  await openPortFromCatalogue(page, "BROWSER-PORT-1");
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
  await page.goto("/hu/kikotok/?area=duna&page=3");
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
    "/hu/kikotok/?area=duna",
  ]) {
    await page.goto(path);
    if (path.includes("87654321"))
      await expect(page.locator("#search-results a")).toHaveText("DUNA TEST");
    if (path.includes("no-such-vessel"))
      await expect(
        page.locator("#search-empty-actions a").first(),
      ).toBeVisible();
    if (path.includes("kikotok"))
      await expect(page.locator("#ports-results li")).toHaveCount(50);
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
