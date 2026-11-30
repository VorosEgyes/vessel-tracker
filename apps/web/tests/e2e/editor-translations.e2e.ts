import { expect, test, type Page } from "@playwright/test";

const gap = {
  key: '<img src=x onerror="alert(1)"> private key',
  domain: "<script>private domain</script>",
  source_lang: "hu",
  lang: "de",
  status: "missing",
  is_placeholder: true,
  has_reviewer: false,
  is_empty: null,
  source_newer: null,
};

async function setup(page: Page, code = 200) {
  const state = {
    code,
    empty: false,
    malformed: false,
    requests: [] as number[],
    release: undefined as (() => void) | undefined,
    blockSecond: false,
  };
  await page.route(/\/api\/admin\/v1\/translation-gaps\?/, async (route) => {
    const requestedPage = Number(
      new URL(route.request().url()).searchParams.get("page"),
    );
    state.requests.push(requestedPage);
    expect(new URL(route.request().url()).searchParams.get("per_page")).toBe(
      "50",
    );
    const data = state.empty
      ? []
      : [{ ...gap, key: requestedPage === 1 ? gap.key : "second page" }];
    const response = {
      data,
      meta: {
        page: state.malformed ? 999 : requestedPage,
        per_page: 50,
        has_more: requestedPage === 1 && !state.empty,
      },
    };
    if (requestedPage === 2 && state.blockSecond)
      await new Promise<void>((resolve) => {
        state.release = resolve;
      });
    await route.fulfill({
      status: state.code,
      headers: {
        "Access-Control-Allow-Origin": new URL(page.url()).origin,
        "Access-Control-Allow-Credentials": "true",
      },
      json: state.code === 200 ? response : { detail: "private server error" },
    });
  });
  await page.goto("/szerkeszto/forditasok/");
  return state;
}

test("translation gaps render metadata as text and paginate bounded requests", async ({
  page,
}) => {
  const logs: string[] = [];
  page.on("console", (message) => logs.push(message.text()));
  const state = await setup(page);
  const list = page.locator("#translation-list");
  await expect(list).toContainText(gap.key);
  await expect(list.locator("img, script")).toHaveCount(0);
  await expect(list).toContainText("Státusz: Hiányzó sor");
  await expect(list).toContainText("Üres: Hiányzó sor");
  await expect(list).toContainText(
    "Forrás újabb: Ismeretlen / nem alkalmazható",
  );
  await expect(list).toContainText("Placeholder: Igen");
  await expect(list).toContainText("Lektor jelölve: Nem");
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute(
    "content",
    "noindex, nofollow",
  );
  await page.locator("#translation-next").click();
  await expect(page.locator("#translation-page")).toHaveText("Oldal 2");
  await expect(list).toContainText("second page");
  await expect(page.locator("#translation-next")).toBeDisabled();
  await page.locator("#translation-previous").click();
  await expect(list).toContainText(gap.key);
  expect(state.requests).toEqual([1, 2, 1]);
  expect(logs.join("\n")).not.toContain("private key");
  expect(logs.join("\n")).not.toContain("private domain");
});

for (const code of [401, 403, 503]) {
  test(`translation gaps report ${code} without showing private data`, async ({
    page,
  }) => {
    const state = await setup(page, code);
    const message =
      code === 401
        ? "munkamenet szükséges"
        : code === 403
          ? "hozzáférés nem engedélyezett"
          : "nincs konfigurálva";
    await expect(page.locator("#translation-status")).toContainText(message);
    await expect(page.locator("#translation-list li")).toHaveCount(0);
    await expect(page.locator("#translation-pagination")).toBeHidden();
    state.code = 200;
    await page.locator("#translation-retry").click();
    await expect(page.locator("#translation-list")).toContainText(gap.key);
  });
}

test("translation gaps clear old rows for an empty response and reject malformed metadata", async ({
  page,
}) => {
  const state = await setup(page);
  await expect(page.locator("#translation-list")).toContainText(gap.key);
  state.empty = true;
  await page.locator("#translation-refresh").click();
  await expect(page.locator("#translation-status")).toContainText(
    "nincs fordítási hiány",
  );
  await expect(page.locator("#translation-list li")).toHaveCount(0);
  await expect(page.locator("#translation-pagination")).toBeHidden();
  state.empty = false;
  state.malformed = true;
  await page.locator("#translation-refresh").click();
  await expect(page.locator("#translation-status")).toContainText(
    "nem tölthető be",
  );
  await expect(page.locator("#translation-list li")).toHaveCount(0);
});

test("late aborted page cannot replace a refreshed view and pagehide clears metadata", async ({
  page,
}) => {
  const state = await setup(page);
  await expect(page.locator("#translation-list")).toContainText(gap.key);
  state.blockSecond = true;
  await page.locator("#translation-next").click();
  await expect.poll(() => state.release !== undefined).toBe(true);
  await expect(page.locator("#translation-status")).toContainText("betöltése");
  await page.locator("#translation-refresh").click();
  await expect(page.locator("#translation-list")).toContainText(gap.key);
  state.release!();
  await expect(page.locator("#translation-page")).toHaveText("Oldal 1");
  await expect(page.locator("#translation-list")).not.toContainText(
    "second page",
  );
  await page.evaluate(() =>
    window.dispatchEvent(new PageTransitionEvent("pagehide")),
  );
  await expect(page.locator("#translation-list li")).toHaveCount(0);
  await page.evaluate(() =>
    window.dispatchEvent(
      new PageTransitionEvent("pageshow", { persisted: true }),
    ),
  );
  await expect(page.locator("#translation-list")).toContainText(gap.key);
});

test("translation gap requests carry private read policies and show nullable metadata honestly", async ({
  page,
}) => {
  await page.addInitScript(() => {
    const original = window.fetch;
    window.fetch = async (input, init) => {
      const request = new Request(input, init);
      if (request.url.includes("/api/admin/v1/translation-gaps")) {
        if (
          request.credentials !== "include" ||
          request.cache !== "no-store" ||
          request.referrerPolicy !== "no-referrer"
        )
          throw new Error("Unsafe private read policies");
        return new Response(
          JSON.stringify({
            data: [
              {
                key: "blank",
                domain: "ui",
                source_lang: "hu",
                lang: "de",
                status: "published",
                is_placeholder: false,
                has_reviewer: true,
                is_empty: true,
                source_newer: true,
              },
              {
                key: "nonblank",
                domain: "ui",
                source_lang: "hu",
                lang: "en",
                status: "draft",
                is_placeholder: false,
                has_reviewer: false,
                is_empty: false,
                source_newer: false,
              },
              {
                key: "unknown",
                domain: "ui",
                source_lang: "hu",
                lang: "hu",
                status: "review",
                is_placeholder: false,
                has_reviewer: false,
                is_empty: null,
                source_newer: null,
              },
            ],
            meta: { page: 1, per_page: 50, has_more: false },
          }),
          { headers: { "Content-Type": "application/json" } },
        );
      }
      return original(input, init);
    };
  });
  await page.goto("/szerkeszto/forditasok/");
  const rows = page.locator("#translation-list li");
  await expect(rows).toHaveCount(3);
  await expect(rows.nth(0)).toContainText("Üres: Igen");
  await expect(rows.nth(0)).toContainText(
    "Forrás újabb: Igen (időbélyeg alapján)",
  );
  await expect(rows.nth(1)).toContainText("Üres: Nem");
  await expect(rows.nth(1)).toContainText(
    "Forrás újabb: Nem (időbélyeg alapján)",
  );
  await expect(rows.nth(2)).toContainText("Üres: Ismeretlen");
});

async function setupEditing(page: Page) {
  const state = {
    text: "forras szoveg",
    status: "missing" as string,
    saved: 0,
    published: 0,
    lastBody: undefined as { text: string; status: string } | undefined,
    lastCsrf: "",
  };
  await page.route(
    /\/api\/admin\/v1\/(?:translation-gaps|csrf|translations)/,
    async (route) => {
      const request = route.request();
      const headers = {
        "Access-Control-Allow-Origin": new URL(page.url()).origin,
        "Access-Control-Allow-Credentials": "true",
        "Access-Control-Allow-Methods": "GET, POST, PATCH, OPTIONS",
        "Access-Control-Allow-Headers": "content-type, x-csrf-token",
      };
      if (request.method() === "OPTIONS") {
        await route.fulfill({ status: 204, headers });
        return;
      }
      const url = new URL(request.url());
      const path = url.pathname;
      if (path.endsWith("/translation-gaps")) {
        await route.fulfill({
          status: 200,
          headers,
          json: {
            data: [{ ...gap, key: "test.key", lang: "de" }],
            meta: { page: 1, per_page: 50, has_more: false },
          },
        });
        return;
      }
      if (path.endsWith("/csrf")) {
        await route.fulfill({
          status: 200,
          headers,
          json: { csrf_token: "A".repeat(43) },
        });
        return;
      }
      if (request.method() === "PATCH") {
        state.saved++;
        state.lastBody = request.postDataJSON() as {
          text: string;
          status: string;
        };
        state.lastCsrf = request.headers()["x-csrf-token"] || "";
        state.text = state.lastBody.text;
        state.status = state.lastBody.status;
        await route.fulfill({ status: 204, headers });
        return;
      }
      if (request.method() === "POST") {
        state.published++;
        state.status = "published";
        await route.fulfill({ status: 204, headers });
        return;
      }
      await route.fulfill({
        status: 200,
        headers,
        json: {
          content_key: "test.key",
          lang: "de",
          text: state.text,
          status: state.status,
        },
      });
    },
  );
  await page.goto("/szerkeszto/forditasok/");
  return state;
}

test("the gap list opens the editor and saves the translation", async ({
  page,
}) => {
  const state = await setupEditing(page);
  await page.getByRole("button", { name: "Szerkesztés" }).click();
  await expect(page.locator("#translation-editor")).toBeVisible();
  await expect(page.locator("#translation-editor-text")).toHaveValue(
    "forras szoveg",
  );
  await expect(page.locator("#translation-editor-text")).toBeEnabled();
  await page.locator("#translation-editor-text").fill("Zieltext");
  await page.locator("#translation-editor-status").selectOption("review");
  await page.locator("#translation-editor-save").click();
  await expect(page.locator("#translation-editor-message")).toContainText(
    "elmentve",
  );
  expect(state.saved).toBe(1);
  expect(state.lastBody).toEqual({ text: "Zieltext", status: "review" });
  expect(state.lastCsrf).toBe("A".repeat(43));
});

test("the editor publishes a translation with the CSRF token", async ({
  page,
}) => {
  const state = await setupEditing(page);
  await page.getByRole("button", { name: "Szerkesztés" }).click();
  await expect(page.locator("#translation-editor")).toBeVisible();
  await expect(page.locator("#translation-editor-text")).toHaveValue(
    "forras szoveg",
  );
  // A meg nem lévő fordítást előbb menteni kell.
  await expect(page.locator("#translation-editor-publish")).toBeDisabled();
  await page.locator("#translation-editor-text").fill("Zieltext");
  await page.locator("#translation-editor-save").click();
  await expect(page.locator("#translation-editor-message")).toContainText(
    "elmentve",
  );
  await page.locator("#translation-editor-publish").click();
  await expect(page.locator("#translation-editor-message")).toContainText(
    "publikálva",
  );
  expect(state.published).toBe(1);
});

test("an empty translation is rejected before the request", async ({
  page,
}) => {
  const state = await setupEditing(page);
  await page.getByRole("button", { name: "Szerkesztés" }).click();
  await expect(page.locator("#translation-editor")).toBeVisible();
  await expect(page.locator("#translation-editor-text")).toHaveValue(
    "forras szoveg",
  );
  await page.locator("#translation-editor-text").fill("   ");
  await page.locator("#translation-editor-save").click();
  await expect(page.locator("#translation-editor-message")).toContainText(
    "nem lehet üres",
  );
  expect(state.saved).toBe(0);
});
