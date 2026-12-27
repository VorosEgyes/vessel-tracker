import { expect, test, type Page } from "@playwright/test";

const csrfToken = "A".repeat(43);

type ClaimFixture = {
  id: number;
  vesselId: number;
  sortName: string;
  slug: string;
  body: string;
  vessel: {
    length_m: string | null;
    beam_m: string | null;
    draught_max_m: string | null;
    passenger_capacity: number | null;
  };
  claimedValues: Record<string, string>;
  origins: { field_name: string; origin: string; value_snapshot: string }[];
};

const CLAIMS: ClaimFixture[] = [
  {
    id: 3,
    vesselId: 7,
    sortName: "TESZTHAJÓ",
    slug: "test-vessel",
    body: "Az operator neve helytelen.",
    vessel: {
      length_m: "85.50",
      beam_m: null,
      draught_max_m: null,
      passenger_capacity: null,
    },
    claimedValues: {},
    origins: [
      { field_name: "length_m", origin: "ais", value_snapshot: "85.50" },
    ],
  },
  {
    id: 4,
    vesselId: 8,
    sortName: "MÁSIKHAJÓ",
    slug: "other-vessel",
    body: "A szélesség helytelen.",
    vessel: {
      length_m: "60.00",
      beam_m: null,
      draught_max_m: "1.80",
      passenger_capacity: 120,
    },
    claimedValues: { beam_m: "11.20" },
    origins: [{ field_name: "beam_m", origin: "ais", value_snapshot: "10.50" }],
  },
];

async function setup(page: Page, options: { holdCsrf?: boolean } = {}) {
  const state = {
    decisions: [] as { claimId: number; action: string; body: unknown }[],
    releaseCsrf: undefined as (() => void) | undefined,
  };
  let csrfGate: Promise<void> | undefined;
  if (options.holdCsrf) {
    csrfGate = new Promise<void>((resolve) => {
      state.releaseCsrf = resolve;
    });
  }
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
      if (csrfGate) await csrfGate;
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
    const detailMatch = /\/claims\/(\d+)$/.exec(path);
    if (detailMatch) {
      const fixture = CLAIMS.find(
        (claim) => claim.id === Number(detailMatch[1]),
      );
      if (!fixture) {
        await route.fulfill({ status: 404, headers });
        return;
      }
      await route.fulfill({
        status: 200,
        headers,
        json: {
          claim: {
            id: fixture.id,
            vessel_id: fixture.vesselId,
            subject: "data_correction",
            body: fixture.body,
            created_at: "2026-01-01T00:00:00Z",
            claimed_values: fixture.claimedValues,
          },
          vessel: {
            id: fixture.vesselId,
            slug: fixture.slug,
            ...fixture.vessel,
          },
          origins: fixture.origins.map((origin) => ({
            ...origin,
            observed_at: "2026-01-01T00:00:00Z",
            confidence: 0.9,
            source_name: null,
          })),
        },
      });
      return;
    }
    await route.fulfill({
      status: 200,
      headers,
      json: {
        data: CLAIMS.map((fixture) => ({
          id: fixture.id,
          vessel_id: fixture.vesselId,
          subject: "data_correction",
          body: fixture.body,
          created_at: "2026-01-01T00:00:00Z",
          sort_name: fixture.sortName,
          slug: fixture.slug,
        })),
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

test("the next claim does not inherit the previous values or reason", async ({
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

  await page.getByRole("button", { name: /MÁSIKHAJÓ/ }).click();
  await expect(page.locator("#claim-editor-title")).toContainText("kérelem #4");
  await expect(page.locator("#claim-length")).toHaveValue("");
  await expect(page.locator("#claim-draught")).toHaveValue("");
  await expect(page.locator("#claim-reason")).toHaveValue("");
  await expect(page.locator("#claim-beam")).toHaveValue("11.20");
  await page.locator("#claim-reason").fill("A szelesseg igazolt");
  await page.locator("#claim-approve").click();
  await expect(page.locator("#claim-editor-message")).toContainText(
    "jóváhagyva",
  );
  expect(state.decisions).toHaveLength(2);
  expect(state.decisions[1]?.claimId).toBe(4);
  expect(state.decisions[1]?.body).toEqual({
    reason: "A szelesseg igazolt",
    values: { beam_m: "11.20" },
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

test("a claim opened while the token loads does not receive the old decision", async ({
  page,
}) => {
  const state = await setup(page, { holdCsrf: true });
  await page.getByRole("button", { name: /TESZTHAJÓ/ }).click();
  await expect(page.locator("#claim-editor")).toBeVisible();
  await page.locator("#claim-length").fill("120.50");
  await page.locator("#claim-reason").fill("A hajotarto igazolja");
  await page.locator("#claim-approve").click();
  await page.getByRole("button", { name: /MÁSIKHAJÓ/ }).click();
  await expect(page.locator("#claim-editor-title")).toContainText("kérelem #4");
  await expect(page.locator("#claim-length")).toHaveValue("");
  state.releaseCsrf?.();
  await expect(page.locator("#claim-editor-title")).toContainText("kérelem #4");
  await expect(page.locator("#claim-length")).toHaveValue("");
  await expect(page.locator("#claim-editor-message")).not.toContainText(
    "jóváhagyva",
  );
  expect(state.decisions).toHaveLength(0);
});
