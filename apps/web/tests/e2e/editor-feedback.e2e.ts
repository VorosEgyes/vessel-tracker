import { expect, test, type Page } from "@playwright/test";

type Status = "new" | "accepted" | "rejected";
const csrfToken = "A".repeat(43);

async function setup(page: Page, vesselId: number | null = null) {
  const state = {
    status: "new" as Status,
    patchStatus: 204,
    csrfStatus: 200,
    detailStatus: 200,
    networkFailure: false,
    patches: 0,
    details: 0,
    csrfHeaders: "",
    decision: "",
    patchRequested: undefined as (() => void) | undefined,
    patchWait: undefined as Promise<void> | undefined,
  };
  const record = () => ({
    id: 123,
    id_text: "123",
    vessel_id: vesselId,
    vessel_id_text: vesselId === null ? null : String(vesselId),
    subject: "correction",
    category: "data_correction",
    body: "<img src=x onerror=alert(1)> private feedback",
    status: state.status,
    created_at: "2026-01-01T00:00:00Z",
    handled_at: state.status === "new" ? null : "2026-01-02T00:00:00Z",
  });
  await page.route(
    /\/api\/admin\/v1\/(?:csrf|feedback(?:\/123)?)(?:\?.*)?$/,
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
      const path = new URL(request.url()).pathname;
      if (path.endsWith("/csrf")) {
        await route.fulfill({
          status: state.csrfStatus,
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
      if (request.method() === "PATCH") {
        state.patches++;
        state.csrfHeaders = request.headers()["x-csrf-token"] || "";
        state.decision = request.postDataJSON().decision;
        state.patchRequested?.();
        await state.patchWait;
        if (state.networkFailure) {
          await route.abort("failed");
          return;
        }
        if (state.patchStatus === 204) state.status = state.decision as Status;
        if (state.patchStatus === 409) state.status = "rejected";
        await route.fulfill({ status: state.patchStatus, headers });
        return;
      }
      if (path.endsWith("/123")) {
        state.details++;
        await route.fulfill({
          status: state.detailStatus,
          headers,
          json: { data: record() },
        });
        return;
      }
      await route.fulfill({
        status: 200,
        headers,
        json: { data: [record()], meta: { page: 1, has_more: false } },
      });
    },
  );
  await page.goto("/szerkeszto/visszajelzesek/");
  await page.locator("#editor-feedback-list button").click();
  await expect(page.locator("#editor-feedback-title")).toHaveText(
    "Visszajelzés #123",
  );
  return state;
}

test("editor review sends a CSRF-bound decision and refreshes the committed status", async ({
  page,
}) => {
  const state = await setup(page);
  await page.locator("#editor-feedback-accept").click();
  await expect(page.locator("#editor-feedback-meta")).toContainText(
    "Elfogadott",
  );
  await expect(page.locator("#editor-feedback-status")).toContainText(
    "feldolgozása megtörtént",
  );
  await expect(page.locator("#editor-feedback-actions")).toBeHidden();
  expect(state.patches).toBe(1);
  expect(state.csrfHeaders).toBe(csrfToken);
  expect(state.decision).toBe("accepted");
  expect(state.details).toBe(2);
  await expect(page.locator("#editor-feedback-body img")).toHaveCount(0);
  await expect(page.locator("#editor-feedback-vessel")).toBeHidden();
});

test("linked feedback points to the claims workflow without status-only actions", async ({
  page,
}) => {
  await setup(page, 42);
  const vesselLink = page.locator("#editor-feedback-vessel a");
  await expect(vesselLink).toHaveAttribute(
    "href",
    "/szerkeszto/adatlap/?id=42",
  );
  const claim = page.locator("#editor-feedback-claim-link");
  await expect(claim).toBeVisible();
  await expect(claim.locator("a")).toHaveAttribute(
    "href",
    "/szerkeszto/keresek/",
  );
  await expect(page.locator("#editor-feedback-note")).toHaveText(
    "Az itteni elfogadás vagy elutasítás csak az üzenet állapotát módosítaná, a hajó adatát nem.",
  );
  await expect(page.locator("#editor-feedback-actions")).toBeHidden();
  await page.locator("#editor-feedback-back").click();
  await expect(page.locator("#editor-feedback-list button")).toHaveText(
    "#123 · Új · Kérelem",
  );
});

test("editor review reloads the winning decision on conflict", async ({
  page,
}) => {
  const state = await setup(page);
  state.patchStatus = 409;
  await page.locator("#editor-feedback-accept").click();
  await expect(page.locator("#editor-feedback-status")).toContainText(
    "időközben már kezelték",
  );
  await expect(page.locator("#editor-feedback-meta")).toContainText(
    "Elutasított",
  );
  await expect(page.locator("#editor-feedback-actions")).toBeHidden();
  expect(state.patches).toBe(1);
});

for (const code of [401, 403, 404, 503]) {
  test(`editor review reports HTTP ${code} without retrying the decision`, async ({
    page,
  }) => {
    // A betoltes es a dontes atfutese a default idokeret alatt elcsuszhat.
    test.slow();
    const state = await setup(page);
    state.patchStatus = code;
    await page.locator("#editor-feedback-reject").click();
    const messages: Record<number, string> = {
      401: "munkamenet szükséges",
      403: "nem engedélyezett",
      404: "nem található",
      503: "nem érhető el",
    };
    await expect(page.locator("#editor-feedback-status")).toContainText(
      messages[code],
    );
    await expect(page.locator("#editor-feedback-actions")).toBeHidden();
    expect(state.patches).toBe(1);
    await page.locator("#editor-feedback-back").click();
    await expect(page.locator("#editor-feedback-list")).toContainText("#123");
    expect(state.patches).toBe(1);
  });
}

test("expired CSRF session prevents the write", async ({ page }) => {
  const state = await setup(page);
  state.csrfStatus = 401;
  await page.locator("#editor-feedback-accept").click();
  await expect(page.locator("#editor-feedback-status")).toContainText(
    "munkamenet szükséges",
  );
  expect(state.patches).toBe(0);
});

test("a lost response requires a fresh authenticated read before another decision", async ({
  page,
}) => {
  const state = await setup(page);
  state.networkFailure = true;
  await page.locator("#editor-feedback-accept").click();
  await expect(page.locator("#editor-feedback-status")).toContainText(
    "eredménye bizonytalan",
  );
  await expect(page.locator("#editor-feedback-actions")).toBeHidden();
  expect(state.patches).toBe(1);
  state.detailStatus = 401;
  await page.locator("#editor-feedback-retry").click();
  await expect(page.locator("#editor-feedback-status")).toContainText(
    "munkamenet szükséges",
  );
  await expect(page.locator("#editor-feedback-actions")).toBeHidden();
  state.detailStatus = 200;
  state.status = "accepted";
  await page.locator("#editor-feedback-retry").click();
  await expect(page.locator("#editor-feedback-meta")).toContainText(
    "Elfogadott",
  );
  await expect(page.locator("#editor-feedback-actions")).toBeHidden();
  expect(state.patches).toBe(1);
});

test("a late server commit after an uncertain result is resolved by conflict and refresh", async ({
  page,
}) => {
  const state = await setup(page);
  state.networkFailure = true;
  await page.locator("#editor-feedback-accept").click();
  await expect(page.locator("#editor-feedback-status")).toContainText(
    "eredménye bizonytalan",
  );
  state.networkFailure = false;
  await page.locator("#editor-feedback-retry").click();
  await expect(page.locator("#editor-feedback-actions")).toBeVisible();
  expect(state.details).toBe(2);
  state.status = "rejected";
  state.patchStatus = 409;
  await page.locator("#editor-feedback-accept").click();
  await expect(page.locator("#editor-feedback-status")).toContainText(
    "időközben már kezelték",
  );
  await expect(page.locator("#editor-feedback-meta")).toContainText(
    "Elutasított",
  );
  await expect(page.locator("#editor-feedback-actions")).toBeHidden();
  expect(state.patches).toBe(2);
  expect(state.details).toBe(3);
});

test("in-flight decisions block double clicks and stale completion cannot change a later view", async ({
  page,
}) => {
  const state = await setup(page);
  let release = () => {};
  state.patchWait = new Promise<void>((resolve) => {
    release = resolve;
  });
  let requested = () => {};
  const sent = new Promise<void>((resolve) => {
    requested = resolve;
  });
  state.patchRequested = requested;
  await page.locator("#editor-feedback-accept").click();
  await sent;
  await expect(page.locator("#editor-feedback-accept")).toBeDisabled();
  await expect(page.locator("#editor-feedback-reject")).toBeDisabled();
  await page.locator("#editor-feedback-accept").dispatchEvent("click");
  expect(state.patches).toBe(1);
  await page.locator("#editor-feedback-back").click();
  await expect(page.locator("#editor-feedback-list")).toContainText("#123");
  await page.locator("#editor-feedback-list button").click();
  await expect(page.locator("#editor-feedback-status")).toContainText(
    "még folyamatban van",
  );
  await expect(page.locator("#editor-feedback-actions")).toBeHidden();
  await page.locator("#editor-feedback-back").click();
  await expect(page.locator("#editor-feedback-list")).toContainText("#123");
  release();
  await expect.poll(() => state.status).toBe("accepted");
  await expect(page.locator("#editor-feedback-detail")).toBeHidden();
  await expect(page.locator("#editor-feedback-list")).toContainText("#123");
  expect(state.patches).toBe(1);
});

test("already handled records offer no decision", async ({ page }) => {
  const state = await setup(page);
  state.status = "rejected";
  await page.locator("#editor-feedback-back").click();
  await page.locator("#editor-feedback-list button").click();
  await expect(page.locator("#editor-feedback-meta")).toContainText(
    "Elutasított",
  );
  await expect(page.locator("#editor-feedback-actions")).toBeHidden();
  expect(state.patches).toBe(0);
});
