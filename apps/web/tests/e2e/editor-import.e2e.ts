import { expect, test } from "@playwright/test";

test("the import screen uploads the CSV and reports the result", async ({
  page,
}) => {
  let uploaded: string | undefined;
  let csrf = "";
  await page.route(/\/api\/admin\/v1\/(?:csrf|imports)/, async (route) => {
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
          csrf_token: "A".repeat(43),
          password_change_required: false,
          email: "editor@example.test",
          role: "editor",
        },
      });
      return;
    }
    uploaded = request.postData() ?? undefined;
    csrf = request.headers()["x-csrf-token"] ?? "";
    await route.fulfill({
      status: 200,
      headers,
      json: {
        written: 2,
        skipped: 1,
        records: 3,
        errors: [{ record_index: 3, field: "eni", code: "invalid_eni" }],
      },
    });
  });
  await page.goto("/szerkeszto/import/");
  await page.waitForLoadState("networkidle");
  await expect(page.locator("#editor-import")).toHaveAttribute(
    "data-import-ready",
    "true",
  );
  await page.locator("#import-file").setInputFiles({
    name: "hajok.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("eni,name\n01234567,HAJO\n"),
  });
  await page.locator("#import-submit").click();
  await expect(page.locator("#import-summary")).toContainText("Beírt hajók: 2");
  await expect(page.locator("#import-summary")).toContainText(
    "kihagyott sorok: 1",
  );
  await expect(page.locator("#import-errors")).toContainText(
    "Sor 3: eni – invalid_eni",
  );
  expect(uploaded).toContain("01234567");
  expect(csrf).toBe("A".repeat(43));
});
