import { expect, test, type Page } from "@playwright/test";

type Key = "feedback" | "claims" | "conflicts" | "translations" | "vessels";

type State = {
  statuses: Record<Key, number>;
  totals: Record<Key, number | null>;
  requests: Record<Key, number>;
  queries: Record<Key, string>;
};

function pathKey(pathname: string): Key {
  if (pathname.endsWith("/vessels")) return "vessels";
  if (pathname.endsWith("/translation-gaps")) return "translations";
  const last = pathname.split("/").pop();
  if (last === "feedback" || last === "claims" || last === "conflicts")
    return last;
  throw new Error(`Unexpected dashboard request: ${pathname}`);
}

async function mount(page: Page): Promise<State> {
  const state: State = {
    statuses: {
      feedback: 200,
      claims: 200,
      conflicts: 200,
      translations: 200,
      vessels: 200,
    },
    totals: {
      feedback: 0,
      claims: 0,
      conflicts: 4,
      translations: 12,
      vessels: 256,
    },
    requests: {
      feedback: 0,
      claims: 0,
      conflicts: 0,
      translations: 0,
      vessels: 0,
    },
    queries: {
      feedback: "",
      claims: "",
      conflicts: "",
      translations: "",
      vessels: "",
    },
  };
  await page.route(
    /\/api\/(?:admin\/v1\/(?:feedback|claims|conflicts|translation-gaps)|v1\/vessels)(?:\?.*)?$/,
    async (route) => {
      const request = route.request();
      const headers = {
        "Access-Control-Allow-Origin": new URL(page.url()).origin,
        "Access-Control-Allow-Credentials": "true",
        "Access-Control-Allow-Methods": "GET, OPTIONS",
        "Access-Control-Allow-Headers": "content-type",
      };
      if (request.method() === "OPTIONS") {
        await route.fulfill({ status: 204, headers });
        return;
      }
      const url = new URL(request.url());
      const key = pathKey(url.pathname);
      state.requests[key]++;
      state.queries[key] = url.search;
      if (state.statuses[key] !== 200) {
        await route.fulfill({ status: state.statuses[key], headers });
        return;
      }
      await route.fulfill({
        status: 200,
        headers,
        json: {
          data: [],
          meta: {
            total: state.totals[key],
            page: 1,
            per_page: 1,
            has_more: false,
          },
        },
      });
    },
  );
  return state;
}

test("the dashboard shows the pending counts and links to the editors", async ({
  page,
}) => {
  const state = await mount(page);
  await page.goto("/szerkeszto/");
  await expect(page.locator("#dashboard-feedback-count")).toHaveText("0");
  await expect(page.locator("#dashboard-claims-count")).toHaveText("0");
  await expect(page.locator("#dashboard-conflicts-count")).toHaveText("4");
  await expect(page.locator("#dashboard-translations-count")).toHaveText("12");
  await expect(page.locator("#dashboard-vessels-count")).toHaveText("256");
  await expect(page.locator("#dashboard-status")).toHaveText("");
  await expect(page.locator("#dashboard-retry")).toBeHidden();
  await expect(page.locator("#dashboard-login")).toBeHidden();
  await expect(
    page.locator('[data-dashboard-card="feedback"] [data-dashboard-chip]'),
  ).toBeVisible();
  await expect(
    page.locator('[data-dashboard-card="claims"] [data-dashboard-chip]'),
  ).toBeVisible();
  await expect(
    page.locator('[data-dashboard-card="conflicts"] [data-dashboard-chip]'),
  ).toBeHidden();
  await expect(
    page.locator('[data-dashboard-card="translations"] [data-dashboard-chip]'),
  ).toBeHidden();
  for (const [key, href] of [
    ["feedback", "/szerkeszto/visszajelzesek/"],
    ["claims", "/szerkeszto/keresek/"],
    ["conflicts", "/szerkeszto/konfliktusok/"],
    ["translations", "/szerkeszto/forditasok/"],
    ["vessels", "/szerkeszto/hajok/"],
  ]) {
    await expect(
      page.locator(`[data-dashboard-card="${key}"]`),
    ).toHaveAttribute("href", href!);
  }
  const feedback = new URLSearchParams(state.queries.feedback);
  expect(feedback.get("status")).toBe("new");
  expect(feedback.get("per_page")).toBe("1");
  for (const key of ["claims", "conflicts", "translations"] as const) {
    expect(new URLSearchParams(state.queries[key]).get("per_page")).toBe("1");
  }
  expect(state.requests.feedback).toBe(1);
  expect(state.requests.claims).toBe(1);
  expect(state.requests.conflicts).toBe(1);
  expect(state.requests.translations).toBe(1);
  expect(state.requests.vessels).toBe(1);
});

test("a failed count stays a dash and the retry reloads only the failed card", async ({
  page,
}) => {
  const state = await mount(page);
  state.statuses.conflicts = 503;
  await page.goto("/szerkeszto/");
  await expect(page.locator("#dashboard-conflicts-count")).toHaveText("–");
  await expect(page.locator("#dashboard-feedback-count")).toHaveText("0");
  await expect(page.locator("#dashboard-vessels-count")).toHaveText("256");
  await expect(page.locator("#dashboard-status")).toContainText(
    "nem érhetők el",
  );
  await expect(page.locator("#dashboard-retry")).toBeVisible();
  await expect(page.locator("#dashboard-login")).toBeHidden();
  expect(state.requests.conflicts).toBe(1);
  state.statuses.conflicts = 200;
  await page.locator("#dashboard-retry").click();
  await expect(page.locator("#dashboard-conflicts-count")).toHaveText("4");
  await expect(page.locator("#dashboard-status")).toHaveText("");
  await expect(page.locator("#dashboard-retry")).toBeHidden();
  expect(state.requests.conflicts).toBe(2);
  expect(state.requests.feedback).toBe(1);
  expect(state.requests.claims).toBe(1);
  expect(state.requests.translations).toBe(1);
  expect(state.requests.vessels).toBe(1);
});

test("an expired session asks for login while the public catalogue count stays visible", async ({
  page,
}) => {
  const state = await mount(page);
  for (const key of [
    "feedback",
    "claims",
    "conflicts",
    "translations",
  ] as const)
    state.statuses[key] = 401;
  await page.goto("/szerkeszto/");
  await expect(page.locator("#dashboard-status")).toContainText(
    "munkamenet szükséges",
  );
  await expect(page.locator("#dashboard-login")).toBeVisible();
  await expect(page.locator("#dashboard-login a")).toHaveAttribute(
    "href",
    "/szerkeszto/bejelentkezes/",
  );
  await expect(page.locator("#dashboard-vessels-count")).toHaveText("256");
  await expect(page.locator("#dashboard-feedback-count")).toHaveText("–");
  await expect(page.locator("#dashboard-conflicts-count")).toHaveText("–");
  await expect(page.locator("#dashboard-retry")).toBeVisible();
});

test("a missing or negative total is not shown as a number", async ({
  page,
}) => {
  const state = await mount(page);
  state.totals.translations = null;
  state.totals.claims = -1;
  await page.goto("/szerkeszto/");
  await expect(page.locator("#dashboard-translations-count")).toHaveText("–");
  await expect(page.locator("#dashboard-claims-count")).toHaveText("–");
  await expect(page.locator("#dashboard-conflicts-count")).toHaveText("4");
  await expect(page.locator("#dashboard-status")).toContainText(
    "nem érhetők el",
  );
  await expect(page.locator("#dashboard-retry")).toBeVisible();
});

test("every editor page links back to the dashboard", async ({ page }) => {
  await page.route(/\/api\/admin\/v1\//, async (route) =>
    route.fulfill({
      status: 401,
      headers: {
        "Access-Control-Allow-Origin": new URL(page.url()).origin,
        "Access-Control-Allow-Credentials": "true",
      },
    }),
  );
  for (const path of [
    "/szerkeszto/visszajelzesek/",
    "/szerkeszto/keresek/",
    "/szerkeszto/konfliktusok/",
    "/szerkeszto/forditasok/",
    "/szerkeszto/hajok/",
    "/szerkeszto/adatlap/",
    "/szerkeszto/import/",
    "/szerkeszto/jelszocsere/",
  ]) {
    await page.goto(path);
    await expect(page.locator('main a[href="/szerkeszto/"]')).toBeVisible();
  }
  await page.goto("/szerkeszto/bejelentkezes/");
  await expect(page.locator('main a[href="/szerkeszto/"]')).toHaveCount(0);
});
