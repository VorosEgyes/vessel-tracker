import { expect, test } from "@playwright/test";

test("port detail returns to filtered list and preserves it when switching language", async ({
  page,
}) => {
  await page.route(/\/api\/v1\/ports\?/, async (route) => {
    const url = new URL(route.request().url());
    const requestedPage = Number(url.searchParams.get("page"));
    if (requestedPage !== 2) return route.continue();
    url.searchParams.set("page", "1");
    const response = await route.fetch({ url: url.toString() });
    const payload = await response.json();
    payload.meta.page = 2;
    await route.fulfill({ response, json: payload });
  });
  await page.goto("/en/kikotok/?area=duna&q=English&country_code=HU&page=2");
  await page.getByRole("link", { name: "English port two" }).click();
  await expect(page.locator("h1")).toHaveText("English port two");
  await page.locator(".languages").getByRole("link", { name: "HU" }).click();
  const back = page.locator(".back-link");
  await expect(back).toHaveAttribute("href", /page=2/);
  await back.click();
  const query = new URL(page.url()).searchParams;
  expect(query.get("area")).toBe("duna");
  expect(query.get("q")).toBe("English");
  expect(query.get("country_code")).toBe("HU");
  expect(query.get("page")).toBe("2");
});

test("invalid port return context cannot redirect to an external site", async ({
  page,
}) => {
  await page.goto("/hu/kikotok/?area=duna");
  await page.locator("#ports-results a").first().click();
  const url = new URL(page.url());
  url.searchParams.set("ports_list", "area=https://example.com");
  await page.goto(url.toString());
  await expect(page.locator(".back-link")).toHaveAttribute(
    "href",
    "/hu/kikotok/?area=duna",
  );
});
