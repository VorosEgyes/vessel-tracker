import { expect, test, type Page } from "@playwright/test";

const csrfToken = "A".repeat(43);

type TranslationRow = {
  lang: string;
  display_name: string | null;
  description: string | null;
};

const OPERATOR = {
  id: 1,
  legal_name: "Magyarországi Állami Hajózási Társaság",
  country_code: "HU",
  website: "https://mahab.hu",
  founded: 1946,
  display_name: "MAHAB",
  translations: [
    { lang: "de", display_name: "MAHAB", description: null },
    { lang: "en", display_name: "MAHAB", description: null },
    {
      lang: "hu",
      display_name: "MAHAB",
      description: "Magyar Hajózási Társaság.",
    },
  ] satisfies TranslationRow[],
};

type PatchCall = {
  id: number;
  body: {
    legal_name: string;
    country_code: string;
    website: string | null;
    founded: number | null;
    translations: TranslationRow[];
  };
  csrf: string | null;
};

async function setup(page: Page, options: { patchStatus?: number } = {}) {
  const state = {
    queries: [] as string[],
    patches: [] as PatchCall[],
  };
  await page.route(
    /\/api\/(?:admin\/v1\/(?:csrf|operators(?:\/\d+)?)|v1\/countries)(?:\?.*)?$/,
    async (route) => {
      const request = route.request();
      const headers = {
        "Access-Control-Allow-Origin": new URL(page.url()).origin,
        "Access-Control-Allow-Credentials": "true",
        "Access-Control-Allow-Methods": "GET, PATCH, OPTIONS",
        "Access-Control-Allow-Headers": "content-type, x-csrf-token",
      };
      if (request.method() === "OPTIONS") {
        await route.fulfill({ status: 204, headers });
        return;
      }
      const url = new URL(request.url());
      if (url.pathname.endsWith("/csrf")) {
        await route.fulfill({
          status: 200,
          headers,
          json: { csrf_token: csrfToken, password_change_required: false },
        });
        return;
      }
      if (url.pathname.endsWith("/countries")) {
        await route.fulfill({
          status: 200,
          headers,
          json: {
            data: [
              { code: "AT", name_local: "Österreich", eu_member: true },
              { code: "HU", name_local: "Magyarország", eu_member: true },
            ],
            meta: { total: 2, page: 1, per_page: 200, has_more: false },
          },
        });
        return;
      }
      if (url.pathname.endsWith("/operators")) {
        state.queries.push(url.search);
        await route.fulfill({
          status: 200,
          headers,
          json: {
            data: [
              {
                id: OPERATOR.id,
                legal_name: OPERATOR.legal_name,
                country_code: OPERATOR.country_code,
                website: OPERATOR.website,
                founded: OPERATOR.founded,
                display_name: OPERATOR.display_name,
              },
            ],
            meta: { total: 1, page: 1, per_page: 50, has_more: false },
          },
        });
        return;
      }
      const detail = /\/operators\/(\d+)$/.exec(url.pathname);
      if (detail) {
        if (request.method() === "PATCH") {
          state.patches.push({
            id: Number(detail[1]),
            body: request.postDataJSON() as PatchCall["body"],
            csrf: request.headers()["x-csrf-token"] ?? null,
          });
          const status = options.patchStatus ?? 204;
          await route.fulfill({
            status,
            headers,
            ...(status === 204
              ? {}
              : { json: { detail: "Invalid operator data" } }),
          });
          return;
        }
        await route.fulfill({
          status: 200,
          headers,
          json: {
            id: OPERATOR.id,
            legal_name: OPERATOR.legal_name,
            country_code: OPERATOR.country_code,
            website: OPERATOR.website,
            founded: OPERATOR.founded,
            translations: OPERATOR.translations,
          },
        });
        return;
      }
      await route.fulfill({ status: 404, headers });
    },
  );
  await page.goto("/szerkeszto/uzemeltetok/");
  return state;
}

test("the operator list opens the editor with every language", async ({
  page,
}) => {
  const state = await setup(page);
  await expect(page.locator("#operator-list")).toContainText(
    "Magyarországi Állami Hajózási Társaság",
  );
  await expect(page.locator("#operator-count")).toContainText(
    "Összesen: 1 üzemeltető",
  );
  await page.locator("#operator-search-input").fill("MAHAB");
  await page.locator("#operator-search-submit").click();
  await expect
    .poll(() => new URLSearchParams(state.queries.at(-1)).get("q"))
    .toBe("MAHAB");
  await page.locator("#operator-list button").first().click();
  await expect(page.locator("#operator-editor")).toBeVisible();
  await expect(page.locator("#operator-editor-id")).toHaveText("#1");
  await expect(page.locator("#operator-legal-name")).toHaveValue(
    "Magyarországi Állami Hajózási Társaság",
  );
  await expect(page.locator("#operator-country")).toHaveValue("HU");
  await expect(page.locator("#operator-website")).toHaveValue(
    "https://mahab.hu",
  );
  await expect(page.locator("#operator-founded")).toHaveValue("1946");
  await expect(page.locator(".operator-language")).toHaveCount(3);
  await expect(page.locator('[data-operator-lang="hu"] input')).toHaveValue(
    "MAHAB",
  );
  await expect(page.locator('[data-operator-lang="hu"] textarea')).toHaveValue(
    "Magyar Hajózási Társaság.",
  );
});

test("saving sends the operator fields and translations with the CSRF token", async ({
  page,
}) => {
  const state = await setup(page);
  await page.locator("#operator-list button").first().click();
  await expect(page.locator("#operator-editor")).toBeVisible();
  await page.locator("#operator-legal-name").fill("Új név Zrt.");
  await page.locator("#operator-website").fill("https://uj.example.hu");
  await page.locator("#operator-founded").fill("2000");
  await page.locator('[data-operator-lang="hu"] input').fill("ÚJ");
  await page
    .locator('[data-operator-lang="de"] textarea')
    .fill("Neue Beschreibung.");
  await page.locator("#operator-save").click();
  await expect(page.locator("#operator-editor-message")).toHaveText(
    "A módosítás mentve.",
  );
  expect(state.patches).toHaveLength(1);
  const sent = state.patches[0]!;
  expect(sent.id).toBe(1);
  expect(sent.csrf).toBe(csrfToken);
  expect(sent.body.legal_name).toBe("Új név Zrt.");
  expect(sent.body.country_code).toBe("HU");
  expect(sent.body.website).toBe("https://uj.example.hu");
  expect(sent.body.founded).toBe(2000);
  expect(sent.body.translations).toEqual([
    {
      lang: "hu",
      display_name: "ÚJ",
      description: "Magyar Hajózási Társaság.",
    },
    { lang: "en", display_name: "MAHAB", description: null },
    { lang: "de", display_name: "MAHAB", description: "Neue Beschreibung." },
  ]);
});

test("a rejected save keeps the form and shows the validation message", async ({
  page,
}) => {
  await setup(page, { patchStatus: 422 });
  await page.locator("#operator-list button").first().click();
  await expect(page.locator("#operator-editor")).toBeVisible();
  await page.locator("#operator-legal-name").fill("Hibás név");
  await page.locator("#operator-save").click();
  await expect(page.locator("#operator-editor-message")).toHaveText(
    "A megadott adatok érvénytelenek. Ellenőrizd a mezőket.",
  );
  await expect(page.locator("#operator-legal-name")).toHaveValue("Hibás név");
});
