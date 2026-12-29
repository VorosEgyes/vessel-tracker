import { expect, test, type Page } from "@playwright/test";

type VesselItem = {
  id: number;
  slug: string;
  name: string;
  name_language: string;
  name_fallback: boolean;
  available_languages: string[];
  photo_count: number;
  vessel_type_name: string;
  vessel_type_name_language: string;
  vessel_type_name_fallback: boolean;
  identifier: string | null;
  operator_name: string | null;
  operating_area: string;
};

function vessel(
  id: number,
  name: string,
  available_languages: string[],
  photo_count = 0,
): VesselItem {
  return {
    id,
    slug: name.toLowerCase().replace(/\s+/g, "-"),
    name,
    name_language: "hu",
    name_fallback: false,
    available_languages,
    photo_count,
    vessel_type_name: "Személyhajó",
    vessel_type_name_language: "hu",
    vessel_type_name_fallback: false,
    identifier: String(87654320 + id),
    operator_name: "Teszt Üzemeltető",
    operating_area: "duna",
  };
}

const completeFields: Record<string, string | null> = {
  length_m: "85.50",
  beam_m: "12.50",
  draught_max_m: "2.50",
  draught_reference: "RNW",
  engine_description: null,
  power_kw: null,
  passenger_capacity: "190",
  build_year: "1985",
  category_code: "cruise_ship",
  operator_id: null,
  home_port_id: null,
  status: "active",
  vessel_type_code: "ERI_8010",
  operating_area: "duna",
  flag_country_code: "HU",
  mmsi: "243070891",
  eni: "87654321",
  imo: null,
  callsign: null,
};

async function setup(page: Page) {
  const state = {
    code: 200,
    items: [
      vessel(7, "DUNA TESZT", ["hu"], 0),
      vessel(8, "KEPES HAJO", ["hu", "en", "de"], 1),
      vessel(9, "HIANYS KEP", ["hu", "de"], 0),
      vessel(10, "KEP NELKUL", ["en"], 0),
    ],
    pageSize: 2,
    requests: [] as { page: number; q: string; perPage: string }[],
    opened: 0,
  };
  await page.route(
    /\/api\/(?:v1\/(?:vessels(?:\?.*)?|vessel-types|vessel-categories|operators|ports|countries)|admin\/v1\/(?:csrf|vessels\/\d+))$/,
    async (route) => {
      const request = route.request();
      const headers = {
        "Access-Control-Allow-Origin": new URL(page.url()).origin,
        "Access-Control-Allow-Credentials": "true",
        "Access-Control-Allow-Methods": "GET, OPTIONS",
        "Access-Control-Allow-Headers": "content-type",
      };
      if (request.method() === "OPTIONS") {
        await route.fulfill({ status: 204, headers });
        return;
      }
      const url = new URL(request.url());
      const path = url.pathname;
      if (path === "/api/admin/v1/csrf") {
        await route.fulfill({
          status: 200,
          headers,
          json: {
            csrf_token: "C".repeat(43),
            password_change_required: false,
            email: "editor@example.test",
            role: "editor",
          },
        });
        return;
      }
      if (path === "/api/v1/vessels") {
        const requestedPage = Number(url.searchParams.get("page") ?? "1");
        const q = (url.searchParams.get("q") ?? "").trim().toLowerCase();
        const perPage = url.searchParams.get("per_page") ?? "";
        state.requests.push({ page: requestedPage, q, perPage });
        expect(url.searchParams.get("area")).toBe("duna");
        expect(url.searchParams.get("lang")).toBe("hu");
        expect(perPage).toBe("200");
        if (state.code !== 200) {
          await route.fulfill({ status: state.code, headers });
          return;
        }
        const matching = q
          ? state.items.filter((item) => item.name.toLowerCase().includes(q))
          : state.items;
        const start = q ? 0 : (requestedPage - 1) * state.pageSize;
        const data = q
          ? matching
          : matching.slice(start, start + state.pageSize);
        const hasMore = q ? false : start + state.pageSize < matching.length;
        await route.fulfill({
          status: 200,
          headers,
          json: {
            data,
            meta: {
              total: matching.length,
              page: requestedPage,
              per_page: 200,
              has_more: hasMore,
            },
          },
        });
        return;
      }
      if (path === "/api/admin/v1/vessels/7") {
        state.opened++;
        await route.fulfill({
          status: 200,
          headers,
          json: {
            id: 7,
            slug: "duna-teszt",
            status: "active",
            mmsi: 243070891,
            eni: "87654321",
            imo: null,
            callsign: null,
            fields: completeFields,
            translations: {
              hu: { name: "DUNA TESZT", description: "A hajó leírása." },
            },
            certificates: [],
            origins: [],
            photos: [],
          },
        });
        return;
      }
      await route.fulfill({
        status: 200,
        headers,
        json: {
          data: [],
          meta: { page: 1, per_page: 200, has_more: false },
        },
      });
    },
  );
  await page.goto("/szerkeszto/forditasok/");
  return state;
}

test("the photo gap list is a filtered vessel sheet picker", async ({
  page,
}) => {
  const state = await setup(page);
  const list = page.locator("#sheet-results");
  await expect(list.locator("li")).toHaveCount(3);
  await expect(list).not.toContainText("KEPES HAJO");
  await expect(list.locator("li").nth(0)).toContainText("DUNA TESZT");
  await expect(list.locator("li").nth(0)).toContainText("Nincs kép");
  await expect(list.locator("li").nth(1)).toContainText("HIANYS KEP");
  await expect(list.locator("li").nth(1)).toContainText("Nincs kép");
  await expect(list.locator("li").nth(2)).toContainText("KEP NELKUL");
  await expect(list.locator("li").nth(2)).toContainText("Nincs kép");
  await expect(page.locator("#sheet-picker-status")).toHaveText(
    "3 hajónak nincs képe",
  );
  await expect(page.locator("#sheet-results a").first()).toHaveAttribute(
    "href",
    "/szerkeszto/forditasok/?id=7",
  );
  await expect(page.locator("h1")).toHaveText("Kép hiánylista");
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute(
    "content",
    "noindex, nofollow",
  );
  expect(state.requests).toEqual([
    { page: 1, q: "", perPage: "200" },
    { page: 2, q: "", perPage: "200" },
  ]);

  await page.locator("#sheet-search input[name='q']").fill("duna");
  await page.locator("#sheet-search button[type='submit']").click();
  await expect(list.locator("li")).toHaveCount(1);
  await expect(list.locator("li")).toContainText("DUNA TESZT");
  await expect(page.locator("#sheet-picker-status")).toHaveText(
    "1 hajónak nincs képe",
  );
  expect(state.requests.at(-1)?.q).toBe("duna");
});

test("the gap list opens the sheet and returns to the filtered list", async ({
  page,
}) => {
  const state = await setup(page);
  await page.locator("#sheet-results a").first().click();
  await expect(page.locator("#sheet-editor")).toBeVisible();
  await expect(page.locator("#sheet-name")).toHaveValue("DUNA TESZT");
  await expect(page.locator("#sheet-description")).toHaveValue(
    "A hajó leírása.",
  );
  await expect(page.locator("#sheet-back")).toHaveText("← Kép hiánylista");
  expect(new URL(page.url()).pathname).toBe("/szerkeszto/forditasok/");
  expect(new URL(page.url()).searchParams.get("id")).toBe("7");
  expect(state.opened).toBe(1);
  await page.locator("#sheet-back").click();
  await expect(page.locator("#sheet-picker")).toBeVisible();
  await expect(page.locator("#sheet-results")).toContainText("DUNA TESZT");
  expect(page.url()).not.toContain("?id=");
  expect(new URL(page.url()).pathname).toBe("/szerkeszto/forditasok/");
});

test("an empty or unavailable gap list is reported honestly", async ({
  page,
}) => {
  const state = await setup(page);
  await expect(page.locator("#sheet-results li")).toHaveCount(3);
  state.code = 503;
  await page.locator("#sheet-search button[type='submit']").click();
  await expect(page.locator("#sheet-results li")).toHaveCount(0);
  await expect(page.locator("#sheet-picker-status")).toContainText(
    "A kép hiánylistát nem sikerült betölteni",
  );
  state.code = 200;
  state.items = [vessel(8, "KEPES HAJO", ["hu", "en", "de"], 2)];
  await page.locator("#sheet-search button[type='submit']").click();
  await expect(page.locator("#sheet-results li")).toHaveCount(0);
  await expect(page.locator("#sheet-picker-status")).toHaveText(
    "Minden hajónak van legalább egy képe.",
  );
});
