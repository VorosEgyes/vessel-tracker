import { expect, test, type Page } from "@playwright/test";

const csrfToken = "B".repeat(43);
const vesselId = 7;

const listItem = {
  id: vesselId,
  slug: "duna-teszt",
  name: "DUNA TESZT",
  name_language: "hu",
  name_fallback: false,
  available_languages: ["hu", "en"],
  vessel_type_name: "Teherhajó",
  vessel_type_name_language: "hu",
  vessel_type_name_fallback: false,
  identifier: "87654321",
  operator_name: "Teszt Üzemeltető",
  operating_area: "duna",
  photo_count: 0,
};

const editingFields: Record<string, string | null> = {
  length_m: "85.50",
  beam_m: "12.50",
  draught_max_m: "2.50",
  draught_reference: "RNW",
  engine_description: "2x1544 LE",
  power_kw: "368",
  passenger_capacity: "190",
  build_year: "1985",
  category_code: "cruise_ship",
  operator_id: "5",
  home_port_id: null,
  status: "active",
  vessel_type_code: "ERI_8010",
  operating_area: "duna",
  flag_country_code: "HU",
  mmsi: "243070891",
  eni: "87654321",
  imo: null,
  callsign: "BRT1234",
};

async function setup(page: Page) {
  const state = {
    fields: { ...editingFields },
    translations: {
      hu: { name: "DUNA TESZT", description: "A teszthajó első útja." },
      en: { name: "DUNA TEST", description: null },
    } as Record<string, { name?: string; description?: string | null }>,
    fieldPatches: 0,
    translationPatches: 0,
    deletes: [] as { csrf: string | null }[],
    lastFieldPatch: undefined as Record<string, unknown> | undefined,
    lastTranslationPatch: undefined as Record<string, unknown> | undefined,
  };
  await page.route(/\/api\//, async (route) => {
    const request = route.request();
    const headers = {
      "Access-Control-Allow-Origin": new URL(page.url()).origin,
      "Access-Control-Allow-Credentials": "true",
      "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
      "Access-Control-Allow-Headers": "content-type, x-csrf-token",
    };
    if (request.method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers });
      return;
    }
    const url = new URL(request.url());
    const path = url.pathname;
    if (path === "/api/v1/vessels") {
      await route.fulfill({
        status: 200,
        headers,
        json: {
          data: [listItem],
          meta: { page: 1, per_page: 200, has_more: false },
        },
      });
      return;
    }
    if (path === "/api/v1/vessel-types") {
      await route.fulfill({
        status: 200,
        headers,
        json: {
          data: [
            {
              code: "ERI_8010",
              un_code_28: null,
              ais_type_code: 70,
              cargo_category: null,
              is_self_propelled: true,
              operating_area: "duna",
              category_code: "cargo_ship",
              name: "Motorfrachtschiff",
              name_language: "hu",
              name_fallback: false,
            },
            {
              code: "ERI_8150",
              un_code_28: null,
              ais_type_code: 60,
              cargo_category: null,
              is_self_propelled: false,
              operating_area: "duna",
              category_code: "barge",
              name: "Frachtkahn",
              name_language: "hu",
              name_fallback: false,
            },
          ],
          meta: { page: 1, per_page: 200, has_more: false },
        },
      });
      return;
    }
    if (path === "/api/v1/vessel-categories") {
      await route.fulfill({
        status: 200,
        headers,
        json: {
          data: [
            {
              code: "cruise_ship",
              sort_order: 10,
              name: "szállodahajó",
              name_language: "hu",
              name_fallback: false,
            },
            {
              code: "cargo_ship",
              sort_order: 40,
              name: "teherhajó",
              name_language: "hu",
              name_fallback: false,
            },
          ],
          meta: { page: 1, per_page: 200, has_more: false },
        },
      });
      return;
    }
    if (path === "/api/v1/operators") {
      await route.fulfill({
        status: 200,
        headers,
        json: {
          data: [
            {
              id: 5,
              legal_name: "Teszt Üzemeltető Kft.",
              country_code: "HU",
              website: null,
              founded: null,
              name: "Teszt Üzemeltető",
              name_language: "hu",
              name_fallback: false,
            },
          ],
          meta: { page: 1, per_page: 200, has_more: false },
        },
      });
      return;
    }
    if (path === "/api/v1/ports") {
      await route.fulfill({
        status: 200,
        headers,
        json: {
          data: [],
          meta: { page: 1, per_page: 200, has_more: false },
        },
      });
      return;
    }
    if (path === "/api/v1/countries") {
      await route.fulfill({
        status: 200,
        headers,
        json: {
          data: [
            { code: "HU", name_local: "Magyarország", eu_member: true },
            { code: "DE", name_local: "Németország", eu_member: true },
          ],
          meta: { page: 1, per_page: 200, has_more: false },
        },
      });
      return;
    }
    if (path.endsWith("/csrf")) {
      await route.fulfill({
        status: 200,
        headers,
        json: {
          csrf_token: csrfToken,
          password_change_required: false,
          email: "editor@example.test",
          role: "editor",
        },
      });
      return;
    }
    if (path.endsWith(`/api/admin/v1/vessels/${vesselId}/i18n`)) {
      expect(request.method()).toBe("PATCH");
      expect(request.headers()["x-csrf-token"]).toBe(csrfToken);
      state.translationPatches++;
      const body = request.postDataJSON() as Record<string, unknown>;
      state.lastTranslationPatch = body;
      const lang = String(body.lang);
      const { lang: _lang, ...values } = body;
      state.translations[lang] = { ...state.translations[lang], ...values };
      await route.fulfill({ status: 204, headers });
      return;
    }
    if (path === `/api/admin/v1/vessels/${vesselId}`) {
      if (request.method() === "DELETE") {
        state.deletes.push({
          csrf: request.headers()["x-csrf-token"] ?? null,
        });
        await route.fulfill({ status: 204, headers });
        return;
      }
      if (request.method() === "PATCH") {
        expect(request.headers()["x-csrf-token"]).toBe(csrfToken);
        state.fieldPatches++;
        const body = request.postDataJSON() as Record<string, unknown>;
        state.lastFieldPatch = body;
        for (const [name, value] of Object.entries(body)) {
          state.fields[name] = value === null ? null : String(value);
        }
        await route.fulfill({ status: 204, headers });
        return;
      }
      await route.fulfill({
        status: 200,
        headers,
        json: {
          id: vesselId,
          slug: "duna-teszt",
          status: state.fields.status,
          mmsi: state.fields.mmsi ? Number(state.fields.mmsi) : null,
          eni: state.fields.eni,
          imo: state.fields.imo,
          callsign: state.fields.callsign,
          fields: state.fields,
          translations: state.translations,
          certificates: [],
          origins: [
            {
              field_name: "length_m",
              origin: "ais",
              value_snapshot: "85.50",
              observed_at: "2026-12-20T10:00:00Z",
              confidence: 0.9,
              source_name: null,
              source_code: null,
              is_current: true,
            },
          ],
          photos: [],
        },
      });
      return;
    }
    await route.fulfill({
      status: 404,
      headers,
      json: { detail: "Not found" },
    });
  });
  return state;
}

test("the editable sheet saves the changed fields with one save button", async ({
  page,
}) => {
  const state = await setup(page);
  await page.goto(`/szerkeszto/adatlap/?id=${vesselId}`);
  await expect(page.locator("#sheet-editor")).toBeVisible();
  await expect(page.locator("#sheet-name")).toHaveValue("DUNA TESZT");
  await expect(page.locator("#sheet-mmsi")).toHaveValue("243070891");
  await expect(page.locator("#sheet-status")).toHaveValue("active");
  await expect(page.locator("#sheet-vessel-type")).toHaveValue("ERI_8010");
  await expect(page.locator("#sheet-flag-country")).toHaveValue("HU");
  await expect(page.locator("#sheet-changes-empty")).toBeVisible();
  // **A MINDEN MEZO SZERKESZTHETO** -> **a statusz, a meret, az
  // azonosito, a zaszlo es a leiras egy mentessel megy**.
  await page.locator("#sheet-status").selectOption("inactive");
  await page.locator("#sheet-length").fill("91.25");
  await page.locator("#sheet-mmsi").fill("243070892");
  await page.locator("#sheet-callsign").fill("UJHIVO");
  await page.locator("#sheet-flag-country").selectOption("DE");
  await page.locator("#sheet-description").fill("Új leírás.");
  await expect(page.locator("#sheet-change-count")).toContainText(
    "mentetlen változás",
  );
  await page.locator("#sheet-save").click();
  await expect(page.locator("#sheet-message")).toHaveText("A mentés sikerült.");
  expect(state.fieldPatches).toBe(1);
  expect(state.lastFieldPatch).toEqual({
    length_m: "91.25",
    status: "inactive",
    flag_country_code: "DE",
    mmsi: "243070892",
    callsign: "UJHIVO",
  });
  expect(state.lastTranslationPatch).toMatchObject({
    lang: "hu",
    description: "Új leírás.",
  });
  await expect(page.locator("#sheet-length")).toHaveValue("91.25");
  await expect(page.locator("#sheet-changes-empty")).toBeVisible();
  await expect(page.locator("#sheet-save")).toBeDisabled();
});

test("an invalid identifier blocks the save before any request", async ({
  page,
}) => {
  const state = await setup(page);
  await page.goto(`/szerkeszto/adatlap/?id=${vesselId}`);
  await expect(page.locator("#sheet-editor")).toBeVisible();
  await page.locator("#sheet-mmsi").fill("123");
  await page.locator("#sheet-save").click();
  await expect(page.locator("#sheet-message")).toContainText("9 számjegy");
  const wrapper = page.locator('[data-field-wrap="mmsi"]');
  await expect(wrapper).toHaveClass(/is-invalid/);
  await expect(wrapper.locator(".sheet-field-error")).toContainText(
    "9 számjegy",
  );
  expect(state.fieldPatches).toBe(0);
  expect(state.translationPatches).toBe(0);
});

test("the language switch edits the translation of another language", async ({
  page,
}) => {
  const state = await setup(page);
  await page.goto(`/szerkeszto/adatlap/?id=${vesselId}`);
  await expect(page.locator("#sheet-editor")).toBeVisible();
  await page.locator('[data-sheet-lang="en"]').click();
  await expect(page.locator('[data-sheet-lang="en"]')).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.locator("#sheet-name")).toHaveValue("DUNA TEST");
  await page.locator("#sheet-name").fill("DONAU TEST");
  await page.locator("#sheet-description").fill("English description.");
  await expect(page.locator("#sheet-changes")).toContainText("EN név");
  await page.locator("#sheet-save").click();
  await expect(page.locator("#sheet-message")).toHaveText("A mentés sikerült.");
  expect(state.fieldPatches).toBe(0);
  expect(state.translationPatches).toBe(1);
  expect(state.lastTranslationPatch).toEqual({
    lang: "en",
    name: "DONAU TEST",
    description: "English description.",
  });
  await expect(page.locator("#sheet-name")).toHaveValue("DONAU TEST");
});

test("changed field shows its origin and can be reverted from the change list", async ({
  page,
}) => {
  await setup(page);
  await page.goto(`/szerkeszto/adatlap/?id=${vesselId}`);
  await expect(page.locator("#sheet-editor")).toBeVisible();
  const origin = page.locator('[data-origin-for="length_m"]');
  await expect(origin).toBeVisible();
  await expect(origin).toContainText("AIS");
  await page.locator("#sheet-length").fill("91.25");
  const fieldWrapper = page.locator('[data-field-wrap="length_m"]');
  await expect(fieldWrapper).toHaveClass(/is-changed/);
  await expect(page.locator("#sheet-changes")).toContainText("Hossz");
  await page.locator("#sheet-changes .sheet-change-revert").first().click();
  await expect(page.locator("#sheet-length")).toHaveValue("85.50");
  await expect(page.locator("#sheet-changes-empty")).toBeVisible();
  await expect(page.locator("#sheet-save")).toBeDisabled();
});

test("discarding all changes restores the saved values", async ({ page }) => {
  await setup(page);
  await page.goto(`/szerkeszto/adatlap/?id=${vesselId}`);
  await expect(page.locator("#sheet-editor")).toBeVisible();
  await page.locator("#sheet-status").selectOption("scrapped");
  await page.locator("#sheet-description").fill("Ideiglenes leírás.");
  await expect(page.locator("#sheet-change-count")).toContainText(
    "mentetlen változás",
  );
  await page.locator("#sheet-discard").click();
  await expect(page.locator("#sheet-status")).toHaveValue("active");
  await expect(page.locator("#sheet-description")).toHaveValue(
    "A teszthajó első útja.",
  );
  await expect(page.locator("#sheet-changes-empty")).toBeVisible();
  await expect(page.locator("#sheet-save")).toBeDisabled();
});

test("the picker lists the public catalogue and opens the editable sheet", async ({
  page,
}) => {
  await setup(page);
  await page.goto("/szerkeszto/adatlap/");
  await expect(page.locator("#sheet-results")).toContainText("DUNA TESZT");
  await page.locator("#sheet-results a").first().click();
  await expect(page.locator("#sheet-editor")).toBeVisible();
  await expect(page.locator("#sheet-name")).toHaveValue("DUNA TESZT");
  expect(new URL(page.url()).searchParams.get("id")).toBe(String(vesselId));
});

test("the picker loads every vessel list page", async ({ page }) => {
  await setup(page);
  const requestedPages: number[] = [];
  await page.route(/\/api\/v1\/vessels(\?.*)?$/, async (route) => {
    const url = new URL(route.request().url());
    const requestedPage = Number(url.searchParams.get("page") ?? "1");
    requestedPages.push(requestedPage);
    const headers = {
      "Access-Control-Allow-Origin": new URL(page.url()).origin,
      "Access-Control-Allow-Credentials": "true",
    };
    await route.fulfill({
      status: 200,
      headers,
      json:
        requestedPage === 1
          ? {
              data: [
                { ...listItem, id: 81, slug: "elso-hajo", name: "ELSŐ HAJÓ" },
              ],
              meta: { page: 1, per_page: 200, has_more: true },
            }
          : {
              data: [
                {
                  ...listItem,
                  id: 82,
                  slug: "masodik-hajo",
                  name: "MÁSODIK HAJÓ",
                },
              ],
              meta: { page: 2, per_page: 200, has_more: false },
            },
    });
  });
  await page.goto("/szerkeszto/adatlap/");
  const results = page.locator("#sheet-results");
  await expect(results).toContainText("ELSŐ HAJÓ");
  await expect(results).toContainText("MÁSODIK HAJÓ");
  expect(requestedPages).toEqual([1, 2]);
});

test("a signed-out click shows the login message in the picker", async ({
  page,
}) => {
  await setup(page);
  await page.route(/\/api\/admin\/v1\/vessels\/\d+$/, async (route) => {
    await route.fulfill({
      status: 401,
      headers: {
        "Access-Control-Allow-Origin": new URL(page.url()).origin,
        "Access-Control-Allow-Credentials": "true",
      },
      json: { detail: "Unauthorized" },
    });
  });
  await page.goto("/szerkeszto/adatlap/");
  await expect(page.locator("#sheet-results")).toContainText("DUNA TESZT");
  await page.locator("#sheet-results a").first().click();
  await expect(page.locator("#sheet-editor")).toBeHidden();
  const status = page.locator("#sheet-picker-status");
  await expect(status).toBeVisible();
  await expect(status).toContainText("jelentkezz be");
  await expect(status).toHaveClass(/is-error/);
});

test("deleting the vessel asks for confirmation, sends the CSRF token and returns to the list", async ({
  page,
}) => {
  const state = await setup(page);
  await page.goto(`/szerkeszto/adatlap/?id=${vesselId}`);
  await expect(page.locator("#sheet-editor")).toBeVisible();
  await expect(page.locator("#sheet-delete")).toBeEnabled();

  page.once("dialog", (dialog) => dialog.dismiss());
  await page.locator("#sheet-delete").click();
  expect(state.deletes).toHaveLength(0);
  await expect(page.locator("#sheet-editor")).toBeVisible();

  page.once("dialog", (dialog) => dialog.accept());
  await page.locator("#sheet-delete").click();
  await expect.poll(() => state.deletes.length).toBe(1);
  expect(state.deletes[0]).toEqual({ csrf: csrfToken });
  await expect(page.locator("#sheet-editor")).toBeHidden();
  await expect(page.locator("#sheet-picker")).toBeVisible();
  await expect(page.locator("#sheet-picker-status")).toContainText(
    "hajó törölve.",
  );
  expect(new URL(page.url()).pathname).toBe("/szerkeszto/adatlap/");
  expect(new URL(page.url()).search).toBe("");
});
