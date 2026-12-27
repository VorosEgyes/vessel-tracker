import { expect, test, type Page } from "@playwright/test";

const csrfToken = "A".repeat(43);

async function setup(page: Page, decisionStatus = 204) {
  const state = {
    decisions: [] as { vesselId: number; field: string; decision: string }[],
  };
  await page.route(/\/api\/admin\/v1\/(?:csrf|conflicts)/, async (route) => {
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
      const body = request.postDataJSON() as { decision: string };
      const parts = path.split("/");
      state.decisions.push({
        vesselId: Number(parts[parts.length - 2]),
        field: parts[parts.length - 1],
        decision: body.decision,
      });
      await route.fulfill({ status: decisionStatus, headers });
      return;
    }
    await route.fulfill({
      status: 200,
      headers,
      json: {
        data: [
          {
            vessel_id: 7,
            field_name: "length_m",
            origins: [
              {
                origin: "ais",
                value_snapshot: "85.50",
                observed_at: "2026-01-01T00:00:00Z",
                confidence: 0.9,
              },
              {
                origin: "editorial",
                value_snapshot: "88.25",
                observed_at: "2026-01-02T00:00:00Z",
                confidence: 1,
              },
            ],
          },
        ],
        meta: { page: 1, per_page: 50, has_more: false },
      },
    });
  });
  await page.goto("/szerkeszto/konfliktusok/");
  return state;
}

test("the conflicts list shows both values for the field", async ({ page }) => {
  await setup(page);
  await expect(page.locator("#conflict-list")).toContainText("length_m");
  await expect(page.locator("#conflict-list")).toContainText("AIS: 85.50");
  await expect(page.locator("#conflict-list")).toContainText(
    "Szerkesztői: 88.25",
  );
});

test("only the origins in the conflict get a decision button", async ({
  page,
}) => {
  await setup(page);
  await expect(
    page.getByRole("button", { name: "Az AIS értéke az igaz" }),
  ).toHaveCount(1);
  await expect(
    page.getByRole("button", { name: "A szerkesztői érték az igaz" }),
  ).toHaveCount(1);
  await expect(
    page.getByRole("button", { name: "Az üzemeltetői állítás az igaz" }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Mindkettő igaz" }),
  ).toHaveCount(1);
});

test("the editor decides which value wins", async ({ page }) => {
  const state = await setup(page);
  await page.getByRole("button", { name: "Az AIS értéke az igaz" }).click();
  await expect(page.locator("#conflict-status")).toContainText("rögzítve");
  expect(state.decisions).toEqual([
    { vesselId: 7, field: "length_m", decision: "ais" },
  ]);
});

test("the editorial value can win", async ({ page }) => {
  const state = await setup(page);
  await page
    .getByRole("button", { name: "A szerkesztői érték az igaz" })
    .click();
  await expect(page.locator("#conflict-status")).toContainText("rögzítve");
  expect(state.decisions).toEqual([
    { vesselId: 7, field: "length_m", decision: "editorial" },
  ]);
});

test("the editor can keep both values current", async ({ page }) => {
  const state = await setup(page);
  await page.getByRole("button", { name: "Mindkettő igaz" }).click();
  await expect(page.locator("#conflict-status")).toContainText("rögzítve");
  expect(state.decisions[0]?.decision).toBe("both");
});

test("a rejected decision shows the specific error", async ({ page }) => {
  await setup(page, 422);
  await page.getByRole("button", { name: "Az AIS értéke az igaz" }).click();
  await expect(page.locator("#conflict-status")).toHaveText(
    "A döntés nem érvényes erre a mezőre.",
  );
});
