import { expect, test, type Page } from "@playwright/test";

const csrfToken = "A".repeat(43);
const vessel = {
  id: 7,
  slug: "test-vessel",
  name: "TESZTHAJÓ",
  name_language: "hu",
  name_fallback: false,
  available_languages: ["hu"],
  vessel_type_name: "Teherhajó",
  vessel_type_name_language: "hu",
  vessel_type_name_fallback: false,
  identifier: "87654321",
  operator_name: null,
  operating_area: "duna",
};

async function setup(page: Page) {
  const state = {
    savedFields: 0,
    savedNames: 0,
    addedCerts: 0,
    removedCerts: 0,
    savedPhoto: undefined as Record<string, unknown> | undefined,
    removedPhoto: false,
    lastFields: undefined as Record<string, unknown> | undefined,
    lastName: undefined as Record<string, unknown> | undefined,
    certificates: [] as { id: number; cert_type: string }[],
  };
  await page.route(/\/api\/(?:v1\/vessels|admin\/v1)/, async (route) => {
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
          data: [vessel],
          meta: { page: 1, per_page: 50, has_more: false },
        },
      });
      return;
    }
    if (path.endsWith("/csrf")) {
      await route.fulfill({
        status: 200,
        headers,
        json: { csrf_token: csrfToken },
      });
      return;
    }
    if (path.endsWith("/photo") && request.method() === "PUT") {
      expect(request.headers()["x-csrf-token"]).toBe(csrfToken);
      state.savedPhoto = request.postDataJSON();
      await route.fulfill({ status: 204, headers });
      return;
    }
    if (path.endsWith("/photo") && request.method() === "DELETE") {
      expect(request.headers()["x-csrf-token"]).toBe(csrfToken);
      state.removedPhoto = true;
      await route.fulfill({ status: 204, headers });
      return;
    }
    if (path.endsWith("/certificates") && request.method() === "POST") {
      state.addedCerts++;
      state.certificates.push({ id: 11, cert_type: "engedely" });
      await route.fulfill({ status: 204, headers });
      return;
    }
    if (path.includes("/certificates/") && request.method() === "DELETE") {
      state.removedCerts++;
      state.certificates = [];
      await route.fulfill({ status: 204, headers });
      return;
    }
    if (path.endsWith("/i18n")) {
      state.savedNames++;
      state.lastName = request.postDataJSON();
      await route.fulfill({ status: 204, headers });
      return;
    }
    if (request.method() === "PATCH") {
      state.savedFields++;
      state.lastFields = request.postDataJSON();
      await route.fulfill({ status: 204, headers });
      return;
    }
    await route.fulfill({
      status: 200,
      headers,
      json: {
        id: vessel.id,
        slug: vessel.slug,
        status: "active",
        mmsi: null,
        eni: "87654321",
        imo: null,
        fields: {
          length_m: "85.50",
          beam_m: null,
          draught_max_m: "2.50",
          gross_tonnage: null,
          deadweight_t: null,
          power_kw: null,
          teu: null,
          passenger_capacity: null,
          build_year: null,
          has_enclosed_deck: null,
          has_toilet: null,
          has_restaurant: null,
          destination: null,
          destination_eta: null,
          draught_reference: null,
          draught_reference_text: null,
        },
        translations: { hu: { name: "TESZTHAJÓ", description: null } },
        certificates: state.certificates,
        origins: [],
      },
    });
  });
  await page.goto("/szerkeszto/hajok/");
  return state;
}

test("the editor uploads and removes a photo with its source and rights", async ({
  page,
}) => {
  const state = await setup(page);
  await page.getByRole("button", { name: /TESZTHAJÓ/ }).click();
  await expect(page.locator("#vessel-length")).toHaveValue("85.50");
  await page.locator("#vessel-photo-file").setInputFiles({
    name: "ship.png",
    mimeType: "image/png",
    buffer: Buffer.from("sample"),
  });
  await page.locator("#vessel-photo-source").fill("Fotós");
  await page.locator("#vessel-photo-rights").fill("Engedéllyel");
  await page.getByRole("button", { name: "Kép feltöltése" }).click();
  await expect(page.locator("#vessel-photo-message")).toHaveText(
    "A kép mentése sikerült.",
  );
  expect(state.savedPhoto).toEqual({
    content: "c2FtcGxl",
    source: "Fotós",
    rights: "Engedéllyel",
  });
  await page.getByRole("button", { name: "Kép eltávolítása" }).click();
  await expect(page.locator("#vessel-photo-message")).toHaveText(
    "A képet eltávolítottuk.",
  );
  expect(state.removedPhoto).toBe(true);
});

test("the vessel list opens the editor with the stored values", async ({
  page,
}) => {
  const state = await setup(page);
  await expect(page.locator("#vessel-list")).toContainText("TESZTHAJÓ");
  await page.getByRole("button", { name: /TESZTHAJÓ/ }).click();
  await expect(page.locator("#vessel-editor")).toBeVisible();
  await expect(page.locator("#vessel-length")).toHaveValue("85.50");
  await expect(page.locator("#vessel-draught")).toHaveValue("2.50");
  expect(state.savedFields).toBe(0);
});

test("the editor saves the corrected fields with the CSRF token", async ({
  page,
}) => {
  const state = await setup(page);
  await page.getByRole("button", { name: /TESZTHAJÓ/ }).click();
  await expect(page.locator("#vessel-length")).toHaveValue("85.50");
  await page.locator("#vessel-length").fill("91.25");
  await page.locator("#vessel-toilet").selectOption("true");
  await page.locator("#vessel-fields-save").click();
  await expect(page.locator("#vessel-fields-message")).toContainText(
    "elmentve",
  );
  expect(state.savedFields).toBe(1);
  expect(state.lastFields).toMatchObject({
    length_m: "91.25",
    has_toilet: true,
    beam_m: null,
  });
});

test("the panel shows the pending changes before the save", async ({
  page,
}) => {
  const state = await setup(page);
  await page.getByRole("button", { name: /TESZTHAJÓ/ }).click();
  await expect(page.locator("#vessel-length")).toHaveValue("85.50");
  await expect(page.locator("#vessel-changes-empty")).toBeVisible();
  await expect(page.locator("#vessel-changes li")).toHaveCount(0);
  await page.locator("#vessel-length").fill("91.25");
  await expect(page.locator("#vessel-changes")).toContainText(
    "length_m: 85.50 → 91.25",
  );
  await expect(page.locator("#vessel-changes-empty")).toBeHidden();
  expect(state.savedFields).toBe(0);
});

test("the editor saves the vessel name", async ({ page }) => {
  const state = await setup(page);
  await page.getByRole("button", { name: /TESZTHAJÓ/ }).click();
  await expect(page.locator("#vessel-editor")).toBeVisible();
  await page.locator("#vessel-name-lang").selectOption("de");
  await page.locator("#vessel-name").fill("TESTSCHIFF");
  await page.locator("#vessel-names-save").click();
  await expect(page.locator("#vessel-names-message")).toContainText("elmentve");
  expect(state.savedNames).toBe(1);
  expect(state.lastName).toEqual({ name: "TESTSCHIFF" });
});

test("the editor adds and removes a certificate", async ({ page }) => {
  const state = await setup(page);
  await page.getByRole("button", { name: /TESZTHAJÓ/ }).click();
  await expect(page.locator("#vessel-editor")).toBeVisible();
  await page.locator("#vessel-cert-type").fill("nemzetkozi engedely");
  await page.locator("#vessel-cert-add").click();
  await expect(page.locator("#vessel-cert-message")).toContainText("elmentve");
  expect(state.addedCerts).toBe(1);
  await page.getByRole("button", { name: "Törlés" }).click();
  await expect(page.locator("#vessel-cert-message")).toContainText("törölve");
  expect(state.removedCerts).toBe(1);
});
