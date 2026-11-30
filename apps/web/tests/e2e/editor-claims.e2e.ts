import { expect, test, type Page } from "@playwright/test";

const csrfToken = "A".repeat(43);

async function setup(page: Page) {
  const state = {
    decisions: [] as { claimId: number; action: string; body: unknown }[],
  };
  await page.route(/\/api\/admin\/v1\/(?:csrf|claims)/, async (route) => {
    const request = route.request();
    const headers = {
      "Access-Control-Allow-Origin": new URL(page.url()).origin,
      "Access-Control-Allow-Credentials": "true",
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
      "Access-Control-Allow-Headers": "content-type, x-csrf-token",
    };
    if (request.method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers });
      return;
    }
    const path = new URL(request.url()).pathname;
    if (path.endsWith("/csrf")) {
      await route.fulfill({
        status: 200,
        headers,
        json: { csrf_token: csrfToken },
      });
      return;
    }
    if (request.method() === "POST") {
      const parts = path.split("/");
      state.decisions.push({
        claimId: Number(parts[parts.length - 2]),
        action: parts[parts.length - 1],
        body: request.postDataJSON(),
      });
      await route.fulfill({ status: 204, headers });
      return;
    }
    if (/\/claims\/\d+$/.test(path)) {
      await route.fulfill({
        status: 200,
        headers,
        json: {
          claim: {
            id: 3,
            vessel_id: 7,
            subject: "data_correction",
            body: "Az operator neve helytelen.",
            created_at: "2026-01-01T00:00:00Z",
          },
          vessel: {
            id: 7,
            slug: "test-vessel",
            length_m: "85.50",
            beam_m: null,
            draught_max_m: null,
            passenger_capacity: null,
          },
          origins: [
            {
              field_name: "length_m",
              origin: "ais",
              value_snapshot: "85.50",
              observed_at: "2026-01-01T00:00:00Z",
              confidence: 0.9,
              source_name: null,
            },
          ],
        },
      });
      return;
    }
    await route.fulfill({
      status: 200,
      headers,
      json: {
        data: [
          {
            id: 3,
            vessel_id: 7,
            subject: "data_correction",
            body: "Az operator neve helytelen.",
            created_at: "2026-01-01T00:00:00Z",
            sort_name: "TESZTHAJÓ",
            slug: "test-vessel",
          },
        ],
        meta: { page: 1, per_page: 50, has_more: false },
      },
    });
  });
  await page.goto("/szerkeszto/keresek/");
  return state;
}

test("the claims list opens the claim with the current values", async ({
  page,
}) => {
  await setup(page);
  await expect(page.locator("#claim-list")).toContainText("TESZTHAJÓ");
  await page.getByRole("button", { name: /TESZTHAJÓ/ }).click();
  await expect(page.locator("#claim-editor")).toBeVisible();
  await expect(page.locator("#claim-editor-body")).toContainText("helytelen");
  await expect(page.locator("#claim-values")).toContainText("length_m: 85.50");
  await expect(page.locator("#claim-values")).toContainText("AIS: 85.50");
});

test("the editor approves a claim with the values and the reason", async ({
  page,
}) => {
  const state = await setup(page);
  await page.getByRole("button", { name: /TESZTHAJÓ/ }).click();
  await expect(page.locator("#claim-editor")).toBeVisible();
  await page.locator("#claim-length").fill("120.50");
  await page.locator("#claim-reason").fill("A hajotarto igazolja");
  await page.locator("#claim-approve").click();
  await expect(page.locator("#claim-editor-message")).toContainText(
    "jóváhagyva",
  );
  expect(state.decisions[0]?.action).toBe("approve");
  expect(state.decisions[0]?.body).toEqual({
    reason: "A hajotarto igazolja",
    values: { length_m: "120.50" },
  });
});

test("the editor rejects a claim with a reason", async ({ page }) => {
  const state = await setup(page);
  await page.getByRole("button", { name: /TESZTHAJÓ/ }).click();
  await expect(page.locator("#claim-editor")).toBeVisible();
  await page.locator("#claim-reason").fill("Nincs elegendo bizonyitek");
  await page.locator("#claim-reject").click();
  await expect(page.locator("#claim-editor-message")).toContainText(
    "elutasítva",
  );
  expect(state.decisions[0]?.action).toBe("reject");
});

test("an approval without a reason is rejected before the request", async ({
  page,
}) => {
  const state = await setup(page);
  await page.getByRole("button", { name: /TESZTHAJÓ/ }).click();
  await expect(page.locator("#claim-editor")).toBeVisible();
  await page.locator("#claim-length").fill("120.50");
  await page.locator("#claim-approve").click();
  await expect(page.locator("#claim-editor-message")).toContainText(
    "indoklás hiányzik",
  );
  expect(state.decisions).toHaveLength(0);
});
