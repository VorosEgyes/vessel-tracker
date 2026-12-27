import { expect, test, type Page } from "@playwright/test";

type Key = "feedback" | "claims" | "conflicts" | "translations";

type VesselItem = { id: number; available_languages: string[] };

type State = {
  statuses: Record<Key, number>;
  totals: Record<Key, number | null>;
  requests: Record<Key, number>;
  queries: Record<Key, string>;
  vesselPages: VesselItem[][];
  vesselMalformed: boolean;
  sessionStatus: number;
  email: string;
};

function pathKey(pathname: string): Key {
  if (pathname.endsWith("/vessels")) return "translations";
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
    },
    totals: {
      feedback: 0,
      claims: 0,
      conflicts: 4,
      translations: 0,
    },
    requests: {
      feedback: 0,
      claims: 0,
      conflicts: 0,
      translations: 0,
    },
    queries: {
      feedback: "",
      claims: "",
      conflicts: "",
      translations: "",
    },
    vesselPages: [
      [
        { id: 1, available_languages: ["hu"] },
        { id: 2, available_languages: ["hu", "en", "de"] },
        { id: 3, available_languages: ["hu", "de"] },
      ],
    ],
    vesselMalformed: false,
    sessionStatus: 200,
    email: "editor@example.test",
  };
  await page.route(
    /\/api\/(?:admin\/v1\/(?:csrf|feedback|claims|conflicts)|v1\/vessels)(?:\?.*)?$/,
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
      if (url.pathname.endsWith("/csrf")) {
        if (state.sessionStatus !== 200) {
          await route.fulfill({ status: state.sessionStatus, headers });
          return;
        }
        await route.fulfill({
          status: 200,
          headers,
          json: {
            csrf_token: "C".repeat(43),
            password_change_required: false,
            email: state.email,
            role: "editor",
          },
        });
        return;
      }
      const key = pathKey(url.pathname);
      state.requests[key]++;
      state.queries[key] = url.search;
      if (state.statuses[key] !== 200) {
        await route.fulfill({ status: state.statuses[key], headers });
        return;
      }
      if (key === "translations") {
        const requestedPage = Number(url.searchParams.get("page") ?? "1");
        const data = state.vesselPages[requestedPage - 1] ?? [];
        await route.fulfill({
          status: 200,
          headers,
          json: {
            data,
            meta: {
              total: 0,
              page: state.vesselMalformed ? 999 : requestedPage,
              per_page: Number(url.searchParams.get("per_page") ?? "200"),
              has_more: requestedPage < state.vesselPages.length,
            },
          },
        });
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
  await expect(page.locator("#dashboard-translations-count")).toHaveText("2");
  await expect(page.locator("#dashboard-status")).toHaveText("");
  await expect(page.locator("#dashboard-retry")).toBeHidden();
  await expect(page.locator("[data-editor-session-email]")).toHaveText(
    "editor@example.test",
  );
  await expect(page.locator("[data-editor-session-role]")).toHaveText(
    "Szerkesztő",
  );
  await expect(page.locator("[data-editor-login-link]")).toBeHidden();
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
  await expect(page.locator('[data-dashboard-card="vessels"]')).toHaveCount(0);
  await expect(
    page.locator('[data-dashboard-card="translations"]'),
  ).toContainText("Hajók, amelyeknek valamelyik nyelvük hiányzik.");
  await expect(
    page.locator('a.dashboard-card[href="/szerkeszto/adatlap/"]'),
  ).toContainText("Adatlapok szerkesztése");
  await expect(
    page.locator('a.dashboard-card[href="/szerkeszto/uzemeltetok/"]'),
  ).toContainText("Üzemeltetők karbantartása");
  for (const [key, href] of [
    ["feedback", "/szerkeszto/visszajelzesek/"],
    ["claims", "/szerkeszto/keresek/"],
    ["conflicts", "/szerkeszto/konfliktusok/"],
    ["translations", "/szerkeszto/forditasok/"],
  ]) {
    await expect(
      page.locator(`[data-dashboard-card="${key}"]`),
    ).toHaveAttribute("href", href!);
  }
  const feedback = new URLSearchParams(state.queries.feedback);
  expect(feedback.get("status")).toBe("new");
  expect(feedback.get("per_page")).toBe("1");
  for (const key of ["claims", "conflicts"] as const) {
    expect(new URLSearchParams(state.queries[key]).get("per_page")).toBe("1");
  }
  const vessels = new URLSearchParams(state.queries.translations);
  expect(vessels.get("area")).toBe("duna");
  expect(vessels.get("lang")).toBe("hu");
  expect(vessels.get("per_page")).toBe("200");
  expect(vessels.get("page")).toBe("1");
  expect(state.requests.feedback).toBe(1);
  expect(state.requests.claims).toBe(1);
  expect(state.requests.conflicts).toBe(1);
  expect(state.requests.translations).toBe(1);
});

test("the missing-language count follows every public list page", async ({
  page,
}) => {
  const state = await mount(page);
  state.vesselPages = [
    [
      { id: 1, available_languages: ["hu"] },
      { id: 2, available_languages: ["hu", "en", "de"] },
    ],
    [
      { id: 3, available_languages: ["hu", "en"] },
      { id: 4, available_languages: ["en"] },
    ],
  ];
  await page.goto("/szerkeszto/");
  await expect(page.locator("#dashboard-translations-count")).toHaveText("3");
  await expect(page.locator("#dashboard-status")).toHaveText("");
  const vessels = new URLSearchParams(state.queries.translations);
  expect(vessels.get("page")).toBe("2");
  expect(vessels.get("per_page")).toBe("200");
  expect(state.requests.translations).toBe(2);
});

test("a failed count stays a dash and the retry reloads only the failed card", async ({
  page,
}) => {
  const state = await mount(page);
  state.statuses.conflicts = 503;
  await page.goto("/szerkeszto/");
  await expect(page.locator("#dashboard-conflicts-count")).toHaveText("–");
  await expect(page.locator("#dashboard-feedback-count")).toHaveText("0");
  await expect(page.locator("#dashboard-translations-count")).toHaveText("2");
  await expect(page.locator("#dashboard-status")).toContainText(
    "nem érhetők el",
  );
  await expect(page.locator("#dashboard-retry")).toBeVisible();
  await expect(page.locator("[data-editor-login-link]")).toBeHidden();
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
});

test("an expired session asks for login while the public vessel list count stays visible", async ({
  page,
}) => {
  const state = await mount(page);
  state.sessionStatus = 401;
  for (const key of ["feedback", "claims", "conflicts"] as const)
    state.statuses[key] = 401;
  await page.goto("/szerkeszto/");
  await expect(page.locator("#dashboard-status")).toContainText(
    "munkamenet szükséges",
  );
  await expect(page.locator("[data-editor-login-link]")).toBeVisible();
  await expect(page.locator("[data-editor-login-link]")).toHaveAttribute(
    "href",
    "/szerkeszto/bejelentkezes/",
  );
  await expect(page.locator("[data-editor-session-identity]")).toBeHidden();
  await expect(page.locator("#dashboard-translations-count")).toHaveText("2");
  await expect(page.locator("#dashboard-feedback-count")).toHaveText("–");
  await expect(page.locator("#dashboard-conflicts-count")).toHaveText("–");
  await expect(page.locator("#dashboard-retry")).toBeVisible();
});

test("a missing or negative total is not shown as a number", async ({
  page,
}) => {
  const state = await mount(page);
  state.vesselMalformed = true;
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
    "/szerkeszto/adatlap/",
    "/szerkeszto/import/",
    "/szerkeszto/uzemeltetok/",
    "/szerkeszto/jelszocsere/",
  ]) {
    await page.goto(path);
    await expect(page.locator('main a[href="/szerkeszto/"]')).toBeVisible();
    await expect(page.locator("[data-editor-login-link]")).toBeVisible();
    await expect(page.locator("[data-editor-session-identity]")).toBeHidden();
  }
  await page.goto("/szerkeszto/bejelentkezes/");
  await expect(page.locator('main a[href="/szerkeszto/"]')).toHaveCount(0);
  await expect(page.locator("[data-editor-login-link]")).toHaveCount(0);
  await expect(page.locator("[data-editor-session-identity]")).toBeHidden();
});
