import { expect, test } from "@playwright/test";

test("live catalogue links require the exact built identity and selected language", async ({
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
    await expect(results.getByRole("link", { name })).toHaveCount(0);
  }
  await expect(
    results.getByText(
      "Die Detailseite ist im aktuellen Build nicht verfügbar.",
    ),
  ).toHaveCount(4);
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
  await expect(page.locator("#results .vessel-name a")).toHaveCount(0);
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
  await expect(page.locator("#results .vessel-name a")).toHaveCount(0);
  manifest = "valid";
  await page.locator("#catalog-retry").click();
  await expect(page.locator("#results .vessel-name a")).toContainText(
    "DUNA TEST",
  );
  await expect(page.locator("#feedback")).toBeHidden();
  await expect(page.locator("#catalog-retry")).toBeHidden();
  await expect(page).toHaveURL(/q=87654321/);
});
