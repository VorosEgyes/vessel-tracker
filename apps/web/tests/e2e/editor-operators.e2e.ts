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
type DeleteCall = {
  id: number;
  csrf: string | null;
};
type CreateCall = {
  body: PatchCall["body"];
  csrf: string | null;
};
type CreatedDetail = {
  id: number;
  legal_name: string;
  country_code: string;
  website: string | null;
  founded: number | null;
  translations: TranslationRow[];
};

async function setup(
  page: Page,
  options: {
    patchStatus?: number;
    postStatus?: number;
    csrfStatus?: number;
  } = {},
) {
  const state = {
    queries: [] as string[],
    patches: [] as PatchCall[],
    posts: [] as CreateCall[],
    deletes: [] as DeleteCall[],
    listRequests: 0,
    createdDetail: null as CreatedDetail | null,
  };
  await page.route(
    /\/api\/(?:admin\/v1\/(?:csrf|operators(?:\/\d+)?)|v1\/countries)(?:\?.*)?$/,
    async (route) => {
      const request = route.request();
      const headers = {
        "Access-Control-Allow-Origin": new URL(page.url()).origin,
        "Access-Control-Allow-Credentials": "true",
        "Access-Control-Allow-Methods": "GET, POST, PATCH, DELETE, OPTIONS",
        "Access-Control-Allow-Headers": "content-type, x-csrf-token",
      };
      if (request.method() === "OPTIONS") {
        await route.fulfill({ status: 204, headers });
        return;
      }
      const url = new URL(request.url());
      if (url.pathname.endsWith("/csrf")) {
        const status = options.csrfStatus ?? 200;
        await route.fulfill({
          status,
          headers,
          ...(status === 200
            ? {
                json: {
                  csrf_token: csrfToken,
                  password_change_required: false,
                  email: "editor@example.test",
                  role: "editor",
                },
              }
            : {}),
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
        if (request.method() === "POST") {
          const body = request.postDataJSON() as PatchCall["body"];
          state.posts.push({
            body,
            csrf: request.headers()["x-csrf-token"] ?? null,
          });
          const status = options.postStatus ?? 201;
          if (status === 201) {
            state.createdDetail = {
              id: 2,
              legal_name: body.legal_name,
              country_code: body.country_code,
              website: body.website,
              founded: body.founded,
              translations: body.translations.map((item) => ({
                lang: item.lang,
                display_name: item.display_name,
                description: item.description,
              })),
            };
            await route.fulfill({
              status,
              headers,
              json: state.createdDetail,
            });
          } else {
            await route.fulfill({
              status,
              headers,
              json: { detail: "Invalid operator data" },
            });
          }
          return;
        }
        state.listRequests++;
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
        if (request.method() === "DELETE") {
          state.deletes.push({
            id: Number(detail[1]),
            csrf: request.headers()["x-csrf-token"] ?? null,
          });
          await route.fulfill({ status: 204, headers });
          return;
        }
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
        if (Number(detail[1]) === 2 && state.createdDetail) {
          await route.fulfill({
            status: 200,
            headers,
            json: state.createdDetail,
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
  await expect(page.locator("[data-editor-session-email]")).toHaveText(
    "editor@example.test",
  );
  await expect(page.locator("[data-editor-login-link]")).toBeHidden();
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
  await expect(page.locator("#operator-save")).toBeDisabled();
  await expect(page.locator("#operator-dirty")).toBeHidden();
  await page.locator("#operator-legal-name").fill("Új név Zrt.");
  await expect(page.locator("#operator-dirty")).toBeVisible();
  await expect(page.locator("#operator-save")).toBeEnabled();
  await page.locator("#operator-website").fill("https://uj.example.hu");
  await page.locator("#operator-founded").fill("2000");
  await page.locator('[data-operator-lang="hu"] input').fill("ÚJ");
  await page.locator('[data-operator-lang-tab="de"]').click();
  await expect(page.locator('[data-operator-lang="de"]')).toBeVisible();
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

test("the country selector uses Hungarian country names and flags", async ({
  page,
}) => {
  await setup(page);
  await page.locator("#operator-list button").first().click();
  await expect(page.locator("#operator-editor")).toBeVisible();
  await expect(page.locator('#operator-country option[value="HU"]')).toHaveText(
    "Magyarország (HU)",
  );
  await expect(page.locator('#operator-country option[value="AT"]')).toHaveText(
    "Ausztria (AT)",
  );
  await expect(
    page.locator("#operator-list .operator-flag").first(),
  ).toHaveText("🇭🇺");
});

test("cancel restores the saved values and an invalid website is rejected", async ({
  page,
}) => {
  const state = await setup(page);
  await page.locator("#operator-list button").first().click();
  await expect(page.locator("#operator-editor")).toBeVisible();
  await expect(page.locator("#operator-save")).toBeDisabled();
  await page.locator("#operator-legal-name").fill("Ideiglenes név");
  await expect(page.locator("#operator-dirty")).toBeVisible();
  await page.locator("#operator-cancel").click();
  await expect(page.locator("#operator-legal-name")).toHaveValue(
    "Magyarországi Állami Hajózási Társaság",
  );
  await expect(page.locator("#operator-dirty")).toBeHidden();
  await expect(page.locator("#operator-save")).toBeDisabled();
  await page.locator("#operator-website").fill("ftp://mahab.hu");
  await page.locator("#operator-save").click();
  await expect(page.locator("#operator-editor-message")).toContainText(
    "http:// vagy https://",
  );
  await expect(page.locator("#operator-website")).toHaveAttribute(
    "aria-invalid",
    "true",
  );
  expect(state.patches).toHaveLength(0);
});

test("signed out the header offers login and hides the identity", async ({
  page,
}) => {
  await setup(page, { csrfStatus: 401 });
  await expect(page.locator("[data-editor-login-link]")).toBeVisible();
  await expect(page.locator("[data-editor-login-link]")).toHaveAttribute(
    "href",
    "/szerkeszto/bejelentkezes/",
  );
  await expect(page.locator("[data-editor-session-identity]")).toBeHidden();
});

test("deleting the operator asks for confirmation, sends the CSRF token and closes the editor", async ({
  page,
}) => {
  const state = await setup(page);
  await page.locator("#operator-list button").first().click();
  await expect(page.locator("#operator-editor")).toBeVisible();
  await expect(page.locator("#operator-delete")).toBeEnabled();

  page.once("dialog", (dialog) => dialog.dismiss());
  await page.locator("#operator-delete").click();
  expect(state.deletes).toHaveLength(0);
  await expect(page.locator("#operator-editor")).toBeVisible();

  page.once("dialog", (dialog) => dialog.accept());
  await page.locator("#operator-delete").click();
  await expect.poll(() => state.deletes.length).toBe(1);
  expect(state.deletes[0]).toEqual({ id: 1, csrf: csrfToken });
  await expect(page.locator("#operator-editor")).toBeHidden();
  await expect(page.locator("#operator-status")).toContainText(
    "A(z) „Magyarországi Állami Hajózási Társaság” üzemeltető törölve.",
  );
  expect(state.listRequests).toBeGreaterThanOrEqual(2);
});

test("a new operator is created with the submitted fields and translations", async ({
  page,
}) => {
  const state = await setup(page);
  await page.locator("#operator-new").click();
  await expect(page.locator("#operator-editor")).toBeVisible();
  await expect(page.locator("#operator-editor-mode")).toHaveText("Létrehozás");
  await expect(page.locator("#operator-editor-name")).toHaveText(
    "Új üzemeltető",
  );
  await expect(page.locator("#operator-editor-id")).toHaveText("");
  await expect(page.locator("#operator-legal-name")).toHaveValue("");
  await expect(page.locator("#operator-country")).toHaveValue("HU");
  await expect(page.locator(".operator-language")).toHaveCount(3);
  await expect(page.locator("#operator-delete")).toBeDisabled();
  await expect(page.locator("#operator-save")).toBeEnabled();

  await page.locator("#operator-legal-name").fill("Új Üzemeltető Kft.");
  await page
    .locator("#operator-website")
    .fill("https://uj-operator.example.hu");
  await page.locator("#operator-founded").fill("2015");
  await page.locator('[data-operator-lang="hu"] input').fill("Új Üzemeltető");
  await page.locator('[data-operator-lang="hu"] textarea').fill("Leírás.");
  await page.locator("#operator-save").click();
  await expect(page.locator("#operator-editor-message")).toHaveText(
    "Az üzemeltető létrehozva.",
  );
  await expect(page.locator("#operator-editor-id")).toHaveText("#2");
  await expect(page.locator("#operator-editor-mode")).toHaveText("Szerkesztés");
  expect(state.posts).toHaveLength(1);
  const sent = state.posts[0]!;
  expect(sent.csrf).toBe(csrfToken);
  expect(sent.body.legal_name).toBe("Új Üzemeltető Kft.");
  expect(sent.body.country_code).toBe("HU");
  expect(sent.body.website).toBe("https://uj-operator.example.hu");
  expect(sent.body.founded).toBe(2015);
  expect(sent.body.translations).toEqual([
    { lang: "hu", display_name: "Új Üzemeltető", description: "Leírás." },
    { lang: "en", display_name: null, description: null },
    { lang: "de", display_name: null, description: null },
  ]);
  expect(state.listRequests).toBeGreaterThanOrEqual(2);
});

test("a rejected creation keeps the form and shows the validation message", async ({
  page,
}) => {
  const state = await setup(page, { postStatus: 422 });
  await page.locator("#operator-new").click();
  await expect(page.locator("#operator-editor")).toBeVisible();
  await page.locator("#operator-legal-name").fill("Hibás üzemeltető");
  await page.locator("#operator-save").click();
  await expect(page.locator("#operator-editor-message")).toHaveText(
    "A megadott adatok érvénytelenek. Ellenőrizd a mezőket.",
  );
  await expect(page.locator("#operator-legal-name")).toHaveValue(
    "Hibás üzemeltető",
  );
  await expect(page.locator("#operator-editor-mode")).toHaveText("Létrehozás");
  expect(state.posts).toHaveLength(1);
});

test("cancel closes the new operator form without sending anything", async ({
  page,
}) => {
  const state = await setup(page);
  await page.locator("#operator-new").click();
  await expect(page.locator("#operator-editor")).toBeVisible();
  await page.locator("#operator-legal-name").fill("Félbehagyott Kft.");
  await expect(page.locator("#operator-dirty")).toBeVisible();
  await page.locator("#operator-cancel").click();
  await expect(page.locator("#operator-editor")).toBeHidden();
  expect(state.posts).toHaveLength(0);
});
