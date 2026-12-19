import { expect, test } from "@playwright/test";

test("port connection pages survive history and language changes independently", async ({
  page,
}) => {
  await page.route(
    /\/api\/v1\/ports\/\d+\/(vessels|operators)\?/,
    async (route) => {
      const url = new URL(route.request().url());
      const requestedPage = Number(url.searchParams.get("page"));
      url.searchParams.set("page", "1");
      const response = await route.fetch({ url: url.toString() });
      const body = await response.json();
      body.meta.page = requestedPage;
      body.meta.has_more = requestedPage === 1;
      await route.fulfill({ response, json: body });
    },
  );
  await page.goto("/hu/kikotok/?area=duna&q=BROWSER-PORT-2");
  await page
    .getByRole("link", { name: "Duna port BROWSER-PORT-2", exact: true })
    .click();
  await expect(page.locator("#port-vessels-next")).toBeEnabled();
  await expect(page.locator("#port-operators-next")).toBeEnabled();
  await page.locator("#port-vessels-next").click();
  await expect(page.locator("#port-vessels-page")).toHaveText("Oldal 2");
  await page.locator("#port-operators-next").click();
  await expect(page.locator("#port-operators-page")).toHaveText("Oldal 2");
  expect(new URL(page.url()).searchParams.get("vessels_page")).toBe("2");
  expect(new URL(page.url()).searchParams.get("operators_page")).toBe("2");
  await page.goBack();
  await expect(page.locator("#port-operators-page")).toHaveText("Oldal 1");
  await expect(page.locator("#port-vessels-page")).toHaveText("Oldal 2");
  await page.goForward();
  await expect(page.locator("#port-operators-page")).toHaveText("Oldal 2");
  await page.locator("nav.languages").getByRole("link", { name: "EN" }).click();
  await expect(page.locator("#port-vessels-page")).toHaveText("Page 2");
  await expect(page.locator("#port-operators-page")).toHaveText("Page 2");
  expect(new URL(page.url()).searchParams.get("vessels_page")).toBe("2");
  expect(new URL(page.url()).searchParams.get("operators_page")).toBe("2");
});

test("invalid port connection pages reset only the affected list", async ({
  page,
}) => {
  // **A MINIMAL ADATLAPON NINCS KIKOTO-LINK** (a 2026-12-13-i keres) ->
  // **a kikotoadatlap a kikoto-katalgusrol nyilik**.
  await page.goto("/hu/kikotok/?area=duna&q=BROWSER-PORT-1");
  await page
    .getByRole("link", { name: "Duna port BROWSER-PORT-1", exact: true })
    .click();
  const url = new URL(page.url());
  url.searchParams.set("vessels_page", "0");
  url.searchParams.set("operators_page", "1");
  await page.goto(url.toString());
  await expect(page.locator("#port-vessels-status")).toHaveText(
    "Érvénytelen oldalszám.",
  );
  await page.locator("#port-vessels-retry").click();
  await expect(page.locator("#port-vessels-results")).toContainText(
    "DUNA TEST",
  );
  expect(new URL(page.url()).searchParams.has("vessels_page")).toBe(false);
  expect(new URL(page.url()).searchParams.get("operators_page")).toBe("1");
});

test("a late port connection response cannot replace the history selection", async ({
  page,
}) => {
  let release!: () => void;
  let started!: () => void;
  let completed!: () => void;
  const pending = new Promise<void>((resolve) => (release = resolve));
  const requestStarted = new Promise<void>((resolve) => (started = resolve));
  const requestCompleted = new Promise<void>(
    (resolve) => (completed = resolve),
  );
  await page.route(/\/api\/v1\/ports\/\d+\/vessels\?/, async (route) => {
    const url = new URL(route.request().url());
    const requestedPage = Number(url.searchParams.get("page"));
    url.searchParams.set("page", "1");
    const response = await route.fetch({ url: url.toString() });
    const body = await response.json();
    body.meta.page = requestedPage;
    body.meta.has_more = requestedPage === 1;
    if (requestedPage === 2) {
      body.data[0].name = "Late response";
      started();
      await pending;
    }
    await route.fulfill({ response, json: body });
    if (requestedPage === 2) completed();
  });
  await page.goto("/hu/kikotok/?area=duna&q=BROWSER-PORT-1");
  await page
    .getByRole("link", { name: "Duna port BROWSER-PORT-1", exact: true })
    .click();
  await page.locator("#port-vessels-next").click();
  await requestStarted;
  await page.goBack();
  await expect(page.locator("#port-vessels-status")).toContainText(
    "Ezen az oldalon 1 hajó szerepel.",
  );
  release();
  await requestCompleted;
  await expect(page.locator("#port-vessels-results")).toContainText(
    "DUNA TEST",
  );
  await expect(page.locator("#port-vessels-results")).not.toContainText(
    "Late response",
  );
  await page.unrouteAll({ behavior: "wait" });
});
