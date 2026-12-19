import { expect, test } from "@playwright/test";

test("port vessels link only to matching built vessel pages", async ({
  page,
}) => {
  // **A MINIMAL ADATLAPON NINCS KIKOTO-LINK** (a 2026-12-13-i keres) ->
  // **a kikotoadatlap a kikoto-katalgusrol nyilik** -> **a magyar
  // katalgus a magyar kikotoadatlapra visz**.
  await page.goto("/hu/kikotok/?area=duna&q=BROWSER-PORT-1");
  await page
    .getByRole("link", { name: "Duna port BROWSER-PORT-1", exact: true })
    .click();
  const vessels = page.locator("#port-vessels-results");
  await expect(
    vessels.getByRole("link", { name: "DUNA TEST" }),
  ).toHaveAttribute("href", "/hu/hajos/browser-test-vessel/");
  await page.route(/\/api\/v1\/ports\/\d+\/vessels\?/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    body.data[0].slug = "new-slug-after-build";
    await route.fulfill({ response, json: body });
  });
  await page.reload();
  await expect(vessels).toContainText("DUNA TEST");
  await expect(vessels.getByRole("link", { name: "DUNA TEST" })).toHaveCount(0);
  await page.unrouteAll({ behavior: "wait" });
  await page.route("**/vessel-paths.json", (route) =>
    route.fulfill({ status: 503 }),
  );
  await page.reload();
  await expect(vessels).toContainText("DUNA TEST");
  await expect(vessels.getByRole("link", { name: "DUNA TEST" })).toHaveCount(0);
  await expect(page.locator("#port-vessels-status")).toContainText(
    "A hajóadatlap-linkek nem ellenőrizhetők",
  );
  await page.unrouteAll({ behavior: "wait" });
  await page.locator("#port-vessels-retry").click();
  await expect(vessels.getByRole("link", { name: "DUNA TEST" })).toBeVisible();
});
