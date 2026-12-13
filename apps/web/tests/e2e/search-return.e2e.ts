import { expect, test } from "@playwright/test";

test("search results return to the same waterway and query through language changes", async ({
  page,
}) => {
  for (const [area, query] of [["duna", "87654321"]]) {
    await page.goto(`/hu/${area}/kereses/?q=${query}`);
    await page.locator("#search-results a").first().click();
    await expect(page.locator(".back-link")).toHaveText(
      "← Vissza a kereséshez",
    );
    await expect(page.locator(".back-link")).toHaveAttribute(
      "href",
      `/hu/${area}/kereses/?q=${query}`,
    );
    await page.locator(".languages").getByRole("link", { name: "EN" }).click();
    await expect(page.locator(".back-link")).toHaveText("← Back to search");
    await page.locator(".languages").getByRole("link", { name: "DE" }).click();
    await expect(page.locator(".back-link")).toHaveText("← Zurück zur Suche");
    await page.locator(".back-link").click();
    await expect(page).toHaveURL(
      new RegExp(`/de/${area}/kereses/\\?q=${query}$`),
    );
    await expect(page.getByRole("search").getByRole("searchbox")).toHaveValue(
      query,
    );
    await expect(page.locator("#search-results a").first()).toBeVisible();
  }
});

test("fallback language and special characters preserve the search context", async ({
  page,
}) => {
  const query = "Duna & /?#";
  await page.route("**/api/v1/search?**", async (route) => {
    const url = new URL(route.request().url());
    url.searchParams.set("q", "87654321");
    const response = await route.fetch({ url: url.toString() });
    const body = await response.json();
    body.data[0].available_languages = ["hu", "en"];
    body.data[0].name_language = "en";
    body.data[0].name_fallback = true;
    await route.fulfill({ response, json: body });
  });
  await page.goto(`/de/duna/kereses/?${new URLSearchParams({ q: query })}`);
  const result = page.locator("#search-results a").first();
  await expect(result).toHaveAttribute("href", /^\/en\/hajos\//);
  await result.click();
  await expect(page.locator(".back-link")).toHaveText("← Back to search");
  await page.locator(".back-link").click();
  const url = new URL(page.url());
  expect(url.pathname).toBe("/en/duna/kereses/");
  expect(url.searchParams.get("q")).toBe(query);
});

test("search uses API-backed details for identities absent from the build", async ({
  page,
}) => {
  await page.route("**/api/v1/search?**", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    const vessel = {
      ...body.data[0],
      id: 90001,
      slug: "built-ship",
      operating_area: "duna",
      available_languages: ["hu", "en"],
    };
    body.data = [
      { ...vessel, name: "Built ship" },
      { ...vessel, id: 90002, name: "New ship" },
      { ...vessel, slug: "changed-ship", name: "Changed slug" },
      { ...vessel, available_languages: ["de", "en"], name: "New language" },
      { ...vessel, available_languages: [], name: "No translation" },
    ];
    await route.fulfill({ response, json: body });
  });
  await page.route("**/vessel-paths.json", (route) =>
    route.fulfill({
      json: [{ id: 90001, slug: "built-ship", area: "duna", lang: "en" }],
    }),
  );
  await page.goto("/de/duna/kereses/?q=87654321");
  const results = page.locator("#search-results");
  await expect(
    results.getByRole("link", { name: "Built ship" }),
  ).toHaveAttribute(
    "href",
    /^\/en\/hajos\/built-ship\/\?search_area=duna&search_query=87654321$/,
  );
  for (const name of [
    "New ship",
    "Changed slug",
    "New language",
    "No translation",
  ])
    await expect(results.getByRole("link", { name })).toHaveAttribute(
      "href",
      /^\/de\/hajoadatlap\/\?id=9000[12]$/,
    );
});

test("search keeps API-backed links on manifest failure and retries without duplicates", async ({
  page,
}) => {
  let manifestFails = true;
  await page.route("**/vessel-paths.json", (route) =>
    manifestFails ? route.fulfill({ status: 503 }) : route.continue(),
  );
  await page.goto("/hu/duna/kereses/?q=87654321");
  await expect(page.locator("#search-results")).toContainText("DUNA TEST");
  await expect(page.locator("#search-results a")).toHaveAttribute(
    "href",
    /^\/hu\/hajoadatlap\/\?id=/,
  );
  await expect(page.locator("#search-feedback")).toContainText(
    "A hajóadatlap-linkek nem ellenőrizhetők",
  );
  await expect(page.locator("#search-empty-actions")).toBeHidden();
  manifestFails = false;
  await page.locator("#search-retry").click();
  await expect(page.locator("#search-results a")).toHaveText("DUNA TEST");
  await expect(page.locator("#search-results tr")).toHaveCount(1);
  await expect(page.locator("#search-retry")).toBeHidden();
  await expect(page.locator("#search-feedback")).toHaveText("Találatok: 1.");
  await expect(page).toHaveURL(/q=87654321/);
});

test("an empty search does not depend on the vessel manifest", async ({
  page,
}) => {
  let manifestRequests = 0;
  await page.route("**/vessel-paths.json", (route) => {
    manifestRequests++;
    return route.fulfill({ status: 503 });
  });
  await page.goto("/hu/duna/kereses/?q=no-such-vessel");
  await expect(page.locator("#search-empty-actions")).toBeVisible();
  await expect(page.locator("#search-retry")).toBeHidden();
  expect(manifestRequests).toBe(0);
});

test("invalid search contexts fall back to catalogue navigation", async ({
  page,
}) => {
  for (const context of [
    "search_area=//evil.test&search_query=ship",
    "search_area=balaton&search_query=ship",
    "search_area=duna&search_area=balaton&search_query=ship",
  ]) {
    await page.goto(`/hu/hajos/browser-test-vessel/?${context}`);
    await expect(page.locator(".back-link")).toHaveText(
      "← Vissza a katalógushoz",
    );
    await expect(page.locator(".back-link")).toHaveAttribute(
      "href",
      "/hu/duna/hajok/",
    );
  }
  await page.goto("/hu/duna/hajok/?q=87654321");
  // **A KATALÓGUS OLDAL STATIKUS** -> **a linkeket a script írja át**
  // (a szűrés a kontextussal együtt) -> **meg kell várni, hogy a link
  // a kontextust hordozza** -> **a kattintás nem a nyers statikus
  // linkre esik** -> **a részletes lap vissza-linkje megőrzi a
  // szűrést**.
  const result = page.locator("#results a").first();
  await expect(result).toHaveAttribute("href", /catalog_area=duna/);
  await result.click();
  await expect(page.locator(".back-link")).toHaveText(
    "← Vissza a katalógushoz",
  );
  await expect(page.locator(".back-link")).toHaveAttribute(
    "href",
    /\/hu\/duna\/hajok\/\?q=87654321/,
  );
  await page.locator(".languages").getByRole("link", { name: "EN" }).click();
  await expect(page.locator(".back-link")).toHaveAttribute(
    "href",
    /\/en\/duna\/hajok\/\?q=87654321/,
  );
});

test("the static catalogue still opens a detail with a catalogue back link", async ({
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
    await visitor.goto("/hu/duna/hajok/");
    await visitor
      .locator("#results")
      .getByRole("link", { name: "DUNA TEST" })
      .click();
    await expect(visitor.locator(".back-link")).toHaveText(
      "← Vissza a katalógushoz",
    );
    await expect(visitor.locator(".back-link")).toHaveAttribute(
      "href",
      "/hu/duna/hajok/",
    );
  } finally {
    await context.close();
  }
});
