import { expect, test } from "@playwright/test";

test("live catalogue uses an API-backed detail when the built identity is unavailable", async ({
  page,
}) => {
  await page.route(/\/api\/v1\/vessels\?/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    const original = body.data[0];
    const vessel = {
      ...original,
      id: 90001,
      slug: "built-ship",
      operating_area: "duna",
      name_language: "en",
      name_fallback: true,
      available_languages: ["en", "hu"],
    };
    body.data = [
      { ...vessel, name: "Built ship" },
      { ...vessel, id: 90002, name: "New ship" },
      { ...vessel, slug: "changed-ship", name: "Changed slug" },
      { ...vessel, operating_area: "balaton", name: "Changed area" },
      {
        ...vessel,
        available_languages: ["de", "en"],
        name: "New language",
      },
    ];
    await route.fulfill({ response, json: body });
  });
  await page.route("**/vessel-paths.json", (route) =>
    route.fulfill({
      json: [{ id: 90001, slug: "built-ship", area: "duna", lang: "en" }],
    }),
  );
  await page.goto("/de/duna/hajok/?q=87654321");
  const results = page.locator("#results");
  await expect(
    results.getByRole("link", { name: "Built ship" }),
  ).toHaveAttribute("href", /^\/en\/hajos\/built-ship\/\?/);
  for (const name of [
    "New ship",
    "Changed slug",
    "Changed area",
    "New language",
  ]) {
    await expect(results).toContainText(name);
    await expect(results.getByRole("link", { name })).toHaveAttribute(
      "href",
      /^\/de\/hajoadatlap\/\?id=9000[12]$/,
    );
  }
  await expect(results).toContainText("Andere Sprache: EN");
});

test("manifest failure keeps the live list and pagination, then retry restores links", async ({
  page,
}) => {
  let manifest: "http-error" | "invalid" | "valid" = "http-error";
  await page.route("**/vessel-paths.json", (route) =>
    manifest === "http-error"
      ? route.fulfill({ status: 503 })
      : manifest === "invalid"
        ? route.fulfill({ json: {} })
        : route.continue(),
  );
  await page.goto("/hu/duna/hajok/?q=87654321");
  await expect(page.locator("#results")).toContainText("DUNA TEST");
  await expect(page.locator("#results .vessel-name a")).toHaveAttribute(
    "href",
    /^\/hu\/hajoadatlap\/\?id=/,
  );
  await expect(page.locator("#feedback")).toContainText(
    "A hajóadatlap-linkek nem ellenőrizhetők",
  );
  await expect(page.locator("#page-label")).toContainText("1");
  await expect(page.locator("#catalog-retry")).toBeVisible();
  manifest = "invalid";
  const invalidResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith("/vessel-paths.json") &&
      response.status() === 200,
  );
  await page.locator("#catalog-retry").click();
  await invalidResponse;
  await expect(page.locator("#catalog-retry")).toBeVisible();
  await expect(page.locator("#results")).toContainText("DUNA TEST");
  await expect(page.locator("#results .vessel-name a")).toHaveAttribute(
    "href",
    /^\/hu\/hajoadatlap\/\?id=/,
  );
  manifest = "valid";
  await page.locator("#catalog-retry").click();
  await expect(page.locator("#results .vessel-name a")).toContainText(
    "DUNA TEST",
  );
  await expect(page.locator("#feedback")).toBeHidden();
  await expect(page.locator("#catalog-retry")).toBeHidden();
  await expect(page).toHaveURL(/q=87654321/);
});

test("an unbuilt vessel opens its current API detail", async ({ page }) => {
  await page.route("**/vessel-paths.json", (route) =>
    route.fulfill({ json: [] }),
  );
  await page.goto("/hu/duna/hajok/?q=87654321");
  // **A STATIKUS SOROKAT A SCRIPT CSERÉLI** -> **a link csak akkor
  // API-visszalink, ha a script már újrarajzolta** -> **meg kell várni
  // a href-re**, mielőtt kattintunk.
  const link = page.locator("#results .vessel-name a").first();
  await expect(link).toHaveAttribute("href", /^\/hu\/hajoadatlap\/\?id=/);
  await link.click();
  await expect(page).toHaveURL(/\/hu\/hajoadatlap\/\?id=\d+$/);
  await expect(page.locator("[data-detail] h1")).toHaveText("DUNA TEST");
  await expect(page.locator(".vessel-ais summary")).toHaveText(
    "Nyers AIS-mérések",
  );
});

test("an unbuilt vessel accepts corrections without requesting supplementary endpoints", async ({
  page,
}) => {
  const supplementaryRequests: string[] = [];
  await page.route(
    /\/api\/v1\/vessels\/\d+\/(aliases|identifiers|certificates)(?:\?|$)/,
    (route) => {
      supplementaryRequests.push(route.request().url());
      return route.fulfill({ status: 503 });
    },
  );
  await page.route("**/vessel-paths.json", (route) =>
    route.fulfill({ json: [] }),
  );
  await page.goto("/hu/duna/hajok/?q=87654321");
  // **A SCRIPT AZ ÚJRAJAZZOLT SOROKAT** -> **a link csak akkor
  // API-visszalink** -> **meg kell várni a href-re**.
  const link = page.locator("#results .vessel-name a").first();
  await expect(link).toHaveAttribute("href", /^\/hu\/hajoadatlap\/\?id=/);
  await link.click();
  await expect(page.locator("[data-detail] h1")).toHaveText("DUNA TEST");
  const id = Number(new URL(page.url()).searchParams.get("id"));
  const correction = page.locator("[data-vessel-correction]");
  await expect(correction).toBeVisible();
  await expect(correction.locator("#correction-form")).toBeHidden();
  await correction.locator("#open-correction").click();
  await correction.locator("#correction-body").fill("Javítás szükséges");
  let payload: unknown;
  await page.route("**/api/v1/feedback", async (route) => {
    payload = route.request().postDataJSON();
    await route.fulfill({ status: 503 });
  });
  await correction.locator("#send-correction").click();
  await expect(correction.locator("#correction-status")).toContainText(
    "nem sikerült",
  );
  await expect(correction.locator("#correction-body")).toHaveValue(
    "Javítás szükséges",
  );
  expect(payload).toEqual({
    vessel_id: id,
    subject: "data_correction",
    category: "data_correction",
    body: "Javítás szükséges",
  });
  await page.unroute("**/api/v1/feedback");
  await page.route("**/api/v1/feedback", (route) =>
    route.fulfill({ status: 201, json: { id: 1, status: "new" } }),
  );
  await correction.locator("#send-correction").click();
  await expect(correction.locator("#correction-status")).toContainText(
    "rögzítettük",
  );
  await expect(correction.locator("#correction-body")).toHaveValue("");
  expect(supplementaryRequests).toEqual([]);
});

test("static and API-backed details show the last position consistently", async ({
  page,
}) => {
  await page.route(/\/api\/v1\/vessels\/\d+\?/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    Object.assign(body.data, {
      last_ais_received_at: "2026-11-30T12:45:00Z",
      last_position_ts: "2026-11-30T12:00:00Z",
      last_position_lat_e7: 475000000,
      last_position_lon_e7: 190000000,
      last_position_sog_mps: "0.00",
      last_position_cog_deg: null,
      last_position_heading_deg: "90.00",
      last_position_source_kind: "ais",
    });
    await route.fulfill({ response, json: body });
  });
  await page.route("**/vessel-paths.json", (route) =>
    route.fulfill({ json: [] }),
  );
  await page.goto("/hu/duna/hajok/?q=87654321");
  // **A SCRIPT AZ ÚJRAJAZZOLT SOROKAT** -> **a link csak akkor
  // API-visszalink** -> **meg kell várni a href-re**.
  const link = page.locator("#results .vessel-name a").first();
  await expect(link).toHaveAttribute("href", /^\/hu\/hajoadatlap\/\?id=/);
  await link.click();
  for (const path of [null, "/hu/hajos/browser-test-vessel/"]) {
    if (path) await page.goto(path);
    const time = (label: string) =>
      page
        .locator(".vessel-ais dl > div")
        .filter({ has: page.locator("dt", { hasText: label }) })
        .locator("dd");
    await expect(time("Utolsó AIS-vétel ideje")).toContainText("12:45 UTC");
    await expect(time("Utolsó pozíció ideje")).toContainText("12:00 UTC");
    const position = page.locator("[data-ais-position-data]");
    await expect(position).toContainText("47.5000000");
    await expect(position).toContainText("19.0000000");
    await expect(position).toContainText("0.00");
    await expect(position).toContainText("90.00");
    // **A HIANYZO SOROK KIESNEK** (a 2026-12-13-i
    // adatlap-egyszerusites) -> **a "Haladasi irany" (a cog null) es
    // a "Pozicio forras-tipusa" (az AIS a default) sora nem latszik**
    // -> **a pozicios panelen nincs "Nincs adat" sor**.
    await expect(position).not.toContainText("Nincs adat");
    await expect(position).not.toContainText("Pozíció forrástípusa");
  }
});
