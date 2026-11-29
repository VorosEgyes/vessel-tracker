import { expect, test } from "@playwright/test";

test("operator fleet separates live areas, paginates independently and handles errors", async ({
  page,
}) => {
  const requests: URL[] = [];
  let failBalaton = true;
  await page.route(/\/api\/v1\/vessels\?/, (route) => {
    const url = new URL(route.request().url());
    requests.push(url);
    const area = url.searchParams.get("area");
    const currentPage = Number(url.searchParams.get("page"));
    if (area === "balaton" && failBalaton)
      return route.fulfill({ status: 503 });
    const data =
      area === "duna"
        ? [
            {
              id: currentPage,
              slug: "fleet-test",
              name: `Fleet ${currentPage}`,
              name_language: "en",
              name_fallback: true,
              available_languages: ["en"],
              vessel_type_name: "Ship",
              vessel_type_name_language: "en",
              vessel_type_name_fallback: true,
              identifier: null,
              status: "active",
              verification_level: "name_only",
              verification_source: "computed",
            },
          ]
        : [];
    return route.fulfill({
      json: {
        data,
        meta: {
          page: currentPage,
          has_more: area === "duna" && currentPage === 1,
        },
      },
    });
  });
  await page.goto("/hu/uzemeltetok/");
  const operator = page
    .locator("main > section > ul > li")
    .filter({ hasText: "Browser test operator" });
  await operator.getByRole("link", { name: "Flotta területenként" }).click();
  const id = page.url().match(/\/uzemeltetok\/(\d+)\//)?.[1];
  expect(id).toBeTruthy();
  const duna = page.locator('[data-fleet-area="duna"]');
  const balaton = page.locator('[data-fleet-area="balaton"]');
  await expect(duna.locator("[data-results]")).toContainText(
    "Fleet 1 · Más nyelven: EN",
  );
  await expect(duna.locator("[data-results] a")).toHaveAttribute(
    "href",
    /\/en\/hajos\/fleet-test\/\?/,
  );
  await expect(balaton.locator("[data-feedback]")).toContainText(
    "nem érhető el",
  );
  await expect(balaton.locator("[data-empty]")).toBeHidden();
  failBalaton = false;
  await balaton.getByRole("button", { name: "Újrapróbálás" }).click();
  await expect(balaton.locator("[data-empty]")).toBeVisible();
  await duna.getByRole("button", { name: "Következő" }).click();
  await expect(duna.locator("[data-page]")).toHaveText("Oldal 2");
  expect(new URL(page.url()).searchParams.get("duna_page")).toBe("2");
  await expect(duna.locator("[data-results]")).toContainText("Fleet 2");
  await expect(balaton.locator("[data-page]")).toHaveText("Oldal 1");
  await page.goBack();
  await expect(duna.locator("[data-page]")).toHaveText("Oldal 1");
  await page.goForward();
  await expect(duna.locator("[data-page]")).toHaveText("Oldal 2");
  expect(requests.every((url) => url.searchParams.get("operator") === id)).toBe(
    true,
  );
  await expect(
    duna.getByRole("link", { name: "Hajók a katalógusban" }),
  ).toHaveAttribute("href", `/hu/duna/hajok/?operator=${id}`);
  await page.locator("nav.languages").getByRole("link", { name: "DE" }).click();
  await expect(page).toHaveURL(new RegExp(`/de/uzemeltetok/${id}/`));
  await expect(
    page.locator('[data-fleet-area="duna"] [data-results]'),
  ).toContainText("Fleet 2");
  expect(new URL(page.url()).searchParams.get("duna_page")).toBe("2");
  expect(requests.at(-1)?.searchParams.get("lang")).toBe("de");
});

test("invalid fleet page is explicit and can be reset independently", async ({
  page,
}) => {
  await page.goto("/hu/uzemeltetok/");
  const href = await page
    .locator("main > section > ul > li")
    .filter({ hasText: "Browser test operator" })
    .getByRole("link", { name: "Flotta területenként" })
    .getAttribute("href");
  await page.goto(`${href}?duna_page=0&balaton_page=1`);
  const duna = page.locator('[data-fleet-area="duna"]');
  await expect(duna.locator("[data-feedback]")).toHaveText(
    "Érvénytelen oldalszám.",
  );
  await expect(duna.locator("[data-results] tr")).toHaveCount(0);
  await duna.getByRole("button", { name: "Vissza az első oldalra" }).click();
  await expect(duna.locator("[data-results]")).toContainText("DUNA TEST");
  expect(new URL(page.url()).searchParams.has("duna_page")).toBe(false);
  expect(new URL(page.url()).searchParams.get("balaton_page")).toBe("1");
});

test("operator fleet exposes labelled build snapshots without JavaScript", async ({
  browser,
  page,
}) => {
  await page.goto("/hu/uzemeltetok/");
  const href = await page
    .locator("main > section > ul > li")
    .filter({ hasText: "Browser test operator" })
    .getByRole("link", { name: "Flotta területenként" })
    .getAttribute("href");
  const context = await browser.newContext({
    baseURL: new URL(page.url()).origin,
    javaScriptEnabled: false,
  });
  try {
    const visitor = await context.newPage();
    await visitor.goto(href!);
    await expect(
      visitor.getByText(/Buildkori első oldal/).first(),
    ).toBeVisible();
    await expect(
      visitor.locator('[data-fleet-area="duna"] [data-results]'),
    ).toContainText("DUNA TEST");
    await expect(
      visitor.locator('[data-fleet-area="balaton"] [data-empty]'),
    ).toBeVisible();
    await expect(visitor.locator("[data-pagination]").first()).toBeHidden();
  } finally {
    await context.close();
  }
});
