import { expect, test } from "@playwright/test";

test("port vessels link only to matching built vessel pages", async ({
  page,
}) => {
  await page.goto("/de/hajos/browser-test-vessel/");
  await page
    .locator(".detail-panel a")
    .filter({ hasText: "Duna port BROWSER-PORT-1" })
    .first()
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
