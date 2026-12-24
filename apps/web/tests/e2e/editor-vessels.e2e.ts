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
// **A MASIK HAJO** (a stale kijeloles tesztje) -> **a listaban ketto
// hajo van** -> **a felhasznalo a token-keres alatt masikra valthat**.
const otherVessel = {
  ...vessel,
  id: 8,
  slug: "other-vessel",
  name: "MÁSODIK HAJÓ",
  identifier: "87654322",
};

async function setup(page: Page) {
  let releaseCsrf: () => void = () => {};
  const csrfGate = new Promise<void>((resolve) => {
    releaseCsrf = resolve;
  });
  const state = {
    savedFields: 0,
    savedNames: 0,
    addedCerts: 0,
    removedCerts: 0,
    savedPhoto: undefined as Record<string, unknown> | undefined,
    savedPhotoPosition: 0,
    removedPhoto: false,
    removedPhotoPosition: 0,
    csrfRequests: 0,
    holdCsrf: false,
    releaseCsrf: () => releaseCsrf(),
    patchedVesselIds: [] as number[],
    certificateVesselIds: [] as number[],
    photos: [] as {
      id: number;
      position: number;
      source: string;
      rights: string;
      updated_at: string;
    }[],
    lastFields: undefined as Record<string, unknown> | undefined,
    lastName: undefined as Record<string, unknown> | undefined,
    translations: {
      hu: { name: "TESZTHAJÓ", description: null },
    } as Record<string, { name?: string; description?: string | null }>,
    certificates: [] as { id: number; cert_type: string }[],
  };
  await page.route(
    /\/api\/(?:v1\/vessels|v1\/vessel-categories|admin\/v1)/,
    async (route) => {
      const request = route.request();
      const headers = {
        "Access-Control-Allow-Origin": new URL(page.url()).origin,
        "Access-Control-Allow-Credentials": "true",
        "Access-Control-Allow-Methods":
          "GET, POST, PUT, PATCH, DELETE, OPTIONS",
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
            data: [vessel, otherVessel],
            meta: { page: 1, per_page: 50, has_more: false },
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
              { code: "cargo_ship", sort_order: 40, name: "Teherhajó" },
              { code: "passenger_ship", sort_order: 20, name: "Személyhajó" },
            ],
            meta: { page: 1, per_page: 200, has_more: false },
          },
        });
        return;
      }
      if (path.endsWith("/csrf")) {
        state.csrfRequests++;
        // **A TOKEN-KERES TARTOZTATASA** -> **a felhasznalo a token
        // UTAN valthat masik hajot** -> **a stale kijeloles tesztje**.
        if (state.holdCsrf) await csrfGate;
        await route.fulfill({
          status: 200,
          headers,
          json: { csrf_token: csrfToken },
        });
        return;
      }
      // **A KÉPHELYEK** (a `0039` bővítés) -> **a pozíció a címben van**.
      const photoMatch = /\/photos\/(\d+)$/.exec(path);
      if (photoMatch && request.method() === "PUT") {
        expect(request.headers()["x-csrf-token"]).toBe(csrfToken);
        const body = request.postDataJSON() as Record<string, unknown>;
        const position = Number(photoMatch[1]);
        state.savedPhoto = body;
        state.savedPhotoPosition = position;
        state.photos = [
          ...state.photos.filter((photo) => photo.position !== position),
          {
            id: 31,
            position,
            source: String(body.source),
            rights: String(body.rights),
            updated_at: "2026-12-13T10:00:00Z",
          },
        ];
        await route.fulfill({ status: 204, headers });
        return;
      }
      if (photoMatch && request.method() === "DELETE") {
        expect(request.headers()["x-csrf-token"]).toBe(csrfToken);
        state.removedPhoto = true;
        state.removedPhotoPosition = Number(photoMatch[1]);
        state.photos = state.photos.filter(
          (photo) => photo.position !== state.removedPhotoPosition,
        );
        await route.fulfill({ status: 204, headers });
        return;
      }
      if (path.endsWith("/certificates") && request.method() === "POST") {
        state.addedCerts++;
        state.certificateVesselIds.push(
          Number(/\/admin\/v1\/vessels\/(\d+)/.exec(path)?.[1] ?? 0),
        );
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
      if (path.endsWith("/i18n") && request.method() === "PATCH") {
        expect(request.headers()["x-csrf-token"]).toBe(csrfToken);
        state.savedNames++;
        const data = request.postDataJSON() as {
          lang: string;
          name?: string;
          description?: string | null;
        };
        const { lang, ...values } = data;
        state.lastName = data;
        state.translations[lang] = { ...state.translations[lang], ...values };
        await route.fulfill({ status: 204, headers });
        return;
      }
      if (request.method() === "PATCH") {
        state.savedFields++;
        state.patchedVesselIds.push(
          Number(/\/admin\/v1\/vessels\/(\d+)/.exec(path)?.[1] ?? 0),
        );
        state.lastFields = request.postDataJSON();
        await route.fulfill({ status: 204, headers });
        return;
      }
      // **A KIVLASZTOTT HAJO AZONOSITOJA** -> **a hajo sajat adatai
      // jonnek vissza** -> **a stale kijeloles tesztje is lathatja,
      // hogy melyik hajora ment a kérés**.
      const requestedId = Number(
        /\/admin\/v1\/vessels\/(\d+)/.exec(path)?.[1] ?? vessel.id,
      );
      await route.fulfill({
        status: 200,
        headers,
        json: {
          id: requestedId,
          slug: vessel.slug,
          status: "active",
          mmsi: null,
          eni: "87654321",
          imo: null,
          fields: {
            length_m: "85.50",
            beam_m: null,
            draught_max_m: "2.50",
            power_kw: null,
            passenger_capacity: null,
            build_year: null,
            draught_reference: null,
            category_code: null,
          },
          translations: state.translations,
          certificates: state.certificates,
          origins: [],
          photos: state.photos,
        },
      });
    },
  );
  await page.goto("/szerkeszto/hajok/");
  return state;
}

test("the editor uploads and removes a photo with its source and rights", async ({
  page,
}) => {
  const state = await setup(page);
  await page.getByRole("button", { name: /TESZTHAJÓ/ }).click();
  await expect(page.locator("#vessel-length")).toHaveValue("85.50");
  // **A GALÉRIA HELYE** (a `0039` bővítés) -> **a 2-es pozíció**.
  await page.locator("#vessel-photo-position").selectOption("2");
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
  expect(state.savedPhotoPosition).toBe(2);
  // **A HELYEK LISTÁJA** -> **a 2-es helyen a forrás látszik**.
  await expect(page.locator("#vessel-photo-slots li").nth(1)).toContainText(
    "Fotós",
  );
  // **A TÖRLÉS** -> **a helyhez tartozó gomb**.
  await page
    .locator("#vessel-photo-slots li")
    .nth(1)
    .getByRole("button", { name: "Törlés" })
    .click();
  await expect(page.locator("#vessel-photo-message")).toHaveText(
    "A képet eltávolítottuk.",
  );
  expect(state.removedPhoto).toBe(true);
  expect(state.removedPhotoPosition).toBe(2);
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
  // **A MOTOR LEIRASA** (a `0040` bovites) -> **a szoveges mezo**.
  await page.locator("#vessel-engine").fill("2x1544 LE");
  await page.locator("#vessel-fields-save").click();
  await expect(page.locator("#vessel-fields-message")).toContainText(
    "elmentve",
  );
  expect(state.savedFields).toBe(1);
  expect(state.lastFields).toMatchObject({
    length_m: "91.25",
    beam_m: null,
    engine_description: "2x1544 LE",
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

test("the editor saves and clears history in the selected language", async ({
  page,
}) => {
  const state = await setup(page);
  await page.getByRole("button", { name: /TESZTHAJÓ/ }).click();
  await expect(page.locator("#vessel-length")).toHaveValue("85.50");
  await page.locator("#vessel-name-lang").selectOption("de");
  await page.locator("#vessel-name").fill("TESTSCHIFF");
  const history = "Erster Absatz.\n\nZweiter Absatz.";
  await page.locator("#vessel-description").fill(history);
  await page.locator("#vessel-names-save").click();
  await expect(page.locator("#vessel-names-message")).toContainText("elmentve");
  expect(state.savedNames).toBe(1);
  expect(state.lastName).toEqual({
    lang: "de",
    name: "TESTSCHIFF",
    description: history,
  });
  const description = page.locator("#vessel-description");
  await expect(description).toHaveValue(history);
  await description.clear();
  await page.locator("#vessel-names-save").click();
  await expect(page.locator("#vessel-names-message")).toContainText("elmentve");
  expect(state.savedNames).toBe(2);
  expect(state.lastName).toEqual({ lang: "de", description: null });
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

test("the editor saves the fields to the vessel it was opened for", async ({
  page,
}) => {
  const state = await setup(page);
  await page.getByRole("button", { name: /TESZTHAJÓ/ }).click();
  await expect(page.locator("#vessel-length")).toHaveValue("85.50");
  await page.locator("#vessel-length").fill("91.25");
  // **A TOKEN-KERES TARTOZTATASA** -> **a felhasznalo kozben masik
  // hajot nyit meg** -> **a rossz hajora nem mehet a mentes**.
  state.holdCsrf = true;
  await page.locator("#vessel-fields-save").click();
  await expect.poll(() => state.csrfRequests).toBeGreaterThan(0);
  await page.getByRole("button", { name: /MÁSODIK HAJÓ/ }).click();
  await expect(page.locator("#vessel-editor-title")).toHaveText("Hajó #8");
  state.releaseCsrf();
  await expect.poll(() => state.savedFields).toBe(1);
  // **A KERES A KIVELASZTOTT HAJORA MEGY** -> **nem a masikra**.
  expect(state.patchedVesselIds).toEqual([vessel.id]);
  // **A PANEL A MASIK HAJON MARAD** -> **a sav nem vonja vissza a
  // kijelolest**.
  await expect(page.locator("#vessel-editor-title")).toHaveText("Hajó #8");
});

test("the editor adds the certificate to the vessel it was opened for", async ({
  page,
}) => {
  const state = await setup(page);
  await page.getByRole("button", { name: /TESZTHAJÓ/ }).click();
  await expect(page.locator("#vessel-editor")).toBeVisible();
  await page.locator("#vessel-cert-type").fill("nemzetkozi engedely");
  // **A TOKEN-KERES TARTOZTATASA** -> **a felhasznalo kozben masik
  // hajot nyit meg** -> **az engedely a rossz hajora nem kerulhet**.
  state.holdCsrf = true;
  await page.locator("#vessel-cert-add").click();
  await expect.poll(() => state.csrfRequests).toBeGreaterThan(0);
  await page.getByRole("button", { name: /MÁSODIK HAJÓ/ }).click();
  await expect(page.locator("#vessel-editor-title")).toHaveText("Hajó #8");
  state.releaseCsrf();
  await expect.poll(() => state.addedCerts).toBe(1);
  // **AZ ENGEDELY A KIVELASZTOTT HAJORA KERUL** -> **nem a masikra**.
  expect(state.certificateVesselIds).toEqual([vessel.id]);
  await expect(page.locator("#vessel-editor-title")).toHaveText("Hajó #8");
});
