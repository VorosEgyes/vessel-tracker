import { expect, test } from "@playwright/test";

test("port filters survive paging and language changes, but reset paging on area or form changes", async ({
  page,
}) => {
  const requests: URL[] = [];
  await page.route(/\/api\/v1\/waterways\?/, (route) =>
    route.fulfill({
      json: {
        data: [
          { id: 1, code: "DUNA" },
          { id: 2, code: "BALATON" },
        ],
        meta: { page: 1, has_more: false },
      },
    }),
  );
  await page.route(/\/api\/v1\/ports\?/, (route) => {
    const url = new URL(route.request().url());
    requests.push(url);
    const currentPage = Number(url.searchParams.get("page"));
    return route.fulfill({
      json: {
        data: [
          {
            id: 999999,
            code: "TEST",
            waterway_id: Number(url.searchParams.get("waterway_id")),
            name: "Test port",
            name_language: "en",
            name_fallback: false,
            available_languages: ["en"],
            port_type: "marina",
            country_code: "HU",
            is_active: true,
          },
        ],
        meta: { page: currentPage, has_more: currentPage === 1 },
      },
    });
  });
  await page.goto("/en/kikotok/?area=duna&page=2");
  await expect(page.locator("#ports-page")).toHaveText("Page 2");
  await page.getByLabel("Name, code or UN/LOCODE").fill("Buda & %");
  await page.getByLabel("Type", { exact: true }).selectOption("marina");
  await page.getByLabel("Country code").fill("hu");
  await page.getByRole("button", { name: "Filter", exact: true }).click();
  await expect(page.locator("#ports-page")).toHaveText("Page 1");
  expect(requests.at(-1)?.searchParams.get("q")).toBe("Buda & %");
  expect(requests.at(-1)?.searchParams.get("port_type")).toBe("marina");
  expect(requests.at(-1)?.searchParams.get("country_code")).toBe("HU");
  expect(requests.at(-1)?.searchParams.get("waterway_id")).toBe("1");
  await page.locator("#ports-next").click();
  await expect(page.locator("#ports-page")).toHaveText("Page 2");
  expect(requests.at(-1)?.searchParams.get("q")).toBe("Buda & %");
  await page.locator('[data-ports-language][lang="de"]').click();
  await expect(page.locator("#ports-page")).toHaveText("Seite 2");
  expect(requests.at(-1)?.searchParams.get("lang")).toBe("de");
  expect(requests.at(-1)?.searchParams.get("port_type")).toBe("marina");
  await page.locator('[data-ports-area="balaton"]').click();
  await expect(page.locator("#ports-page")).toHaveText("Seite 1");
  expect(requests.at(-1)?.searchParams.get("waterway_id")).toBe("2");
  expect(requests.at(-1)?.searchParams.get("country_code")).toBe("HU");
  await page.locator("#ports-clear").click();
  await expect(page.locator("#ports-page")).toHaveText("Seite 1");
  await expect(page.getByLabel("Typ", { exact: true })).toHaveValue("");
  expect(requests.at(-1)?.searchParams.has("q")).toBe(false);
  expect(requests.at(-1)?.searchParams.has("country_code")).toBe(false);
});

test("unknown types remain selectable and malformed countries do not reach the API", async ({
  page,
}) => {
  let portRequests = 0;
  await page.route(/\/api\/v1\/waterways\?/, (route) =>
    route.fulfill({
      json: {
        data: [{ id: 1, code: "DUNA" }],
        meta: { page: 1, has_more: false },
      },
    }),
  );
  await page.route(/\/api\/v1\/ports\?/, (route) => {
    portRequests++;
    const url = new URL(route.request().url());
    if (url.searchParams.get("country_code") === "ZZ")
      return route.fulfill({
        json: { data: [], meta: { page: 1, has_more: false } },
      });
    return route.fulfill({ status: 503 });
  });
  await page.goto(
    "/hu/kikotok/?area=duna&port_type=future_type&country_code=HUN",
  );
  await expect(page.getByLabel("Típus", { exact: true })).toHaveValue(
    "future_type",
  );
  await expect(page.locator("#ports-feedback")).toContainText("kétbetűs");
  await expect(page.getByLabel("Országkód")).toHaveAttribute(
    "aria-invalid",
    "true",
  );
  expect(portRequests).toBe(0);
  await page.getByLabel("Országkód").fill("ZZ");
  await page.getByRole("button", { name: "Szűrés" }).click();
  await expect(page.locator("#ports-feedback")).toContainText(
    "nincs nyilvántartott hely",
  );
  expect(portRequests).toBe(1);
  await page.getByLabel("Országkód").fill("HU");
  await page.getByRole("button", { name: "Szűrés" }).click();
  await expect(page.locator("#ports-feedback")).toContainText("nem érhető el");
  expect(portRequests).toBe(2);
});
