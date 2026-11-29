import { expect, test } from "@playwright/test";

const labels = {
  hu: ["Mit tehetsz?", "Keresés a másik vízterületen: Balaton"],
  en: ["What can you do?", "Search the other waterway: Lake Balaton"],
  de: ["Was können Sie tun?", "Im anderen Gewässer suchen: Balaton"],
} as const;

// A cold browser start can exceed the default expect timeout; the suggestions
// still have to appear.
const visible = { timeout: 15_000 };

test("empty results offer localized, area-aware paths and preserve the query", async ({
  page,
}) => {
  const query = '<img src=x onerror=alert(1)> & /?# "';
  await page.route("**/api/v1/search?**", (route) =>
    route.fulfill({
      json: { data: [], meta: { has_more: false, area_hint: null } },
    }),
  );
  for (const [lang, [heading, other]] of Object.entries(labels)) {
    for (const area of ["duna", "balaton"]) {
      await page.goto(
        `/${lang}/${area}/kereses/?${new URLSearchParams({ q: query })}`,
      );
      const actions = page.locator("#search-empty-actions");
      await expect(actions).toBeVisible(visible);
      await expect(actions.getByRole("heading", { name: heading })).toBeVisible(
        visible,
      );
      await expect(page.locator("#search-feedback")).toContainText(query);
      await expect(page.locator("#search-feedback img")).toHaveCount(0);
      const links = actions.locator("li a");
      await expect(links.nth(0)).toHaveAttribute(
        "href",
        `/${lang}/${area}/hajok/`,
      );
      await expect(links.last()).toHaveAttribute(
        "href",
        `/${lang}/kikotok/?area=${area}`,
      );
      const otherArea = area === "duna" ? "balaton" : "duna";
      const link = actions.locator("a[data-search-link]");
      if (area === "duna") await expect(link).toHaveText(other);
      const destination = new URL(
        (await link.getAttribute("href"))!,
        page.url(),
      );
      expect(destination.pathname).toBe(`/${lang}/${otherArea}/kereses/`);
      expect(destination.searchParams.get("q")).toBe(query);
    }
  }
  await page.locator("#search-empty-actions a[data-search-link]").click();
  await expect(page).toHaveURL(new RegExp(`/de/duna/kereses/\\?`));
  await expect(page.locator("#search-empty-actions")).toBeVisible(visible);
  await page.goBack();
  await expect(page.locator("#search-empty-actions")).toBeVisible(visible);
  expect(new URL(page.url()).searchParams.get("q")).toBe(query);
  await page.goForward();
  await expect(page.locator("#search-empty-actions")).toBeVisible(visible);
  expect(new URL(page.url()).searchParams.get("q")).toBe(query);
  await page.locator(".languages").getByRole("link", { name: "EN" }).click();
  await expect(page.locator("#search-empty-actions")).toBeVisible(visible);
  expect(new URL(page.url()).pathname).toBe("/en/duna/kereses/");
  expect(new URL(page.url()).searchParams.get("q")).toBe(query);
});

test("a cross-waterway match hint remains visible with the suggestions", async ({
  page,
}) => {
  await page.route("**/api/v1/search?**", (route) =>
    route.fulfill({
      json: {
        data: [],
        meta: {
          has_more: false,
          area_hint: { other_area: "balaton", has_matches: true },
        },
      },
    }),
  );
  await page.goto("/en/duna/kereses/?q=missing");
  await expect(page.locator("#search-feedback")).toContainText(
    "There are matches in the other waterway.",
  );
  await expect(page.getByRole("link", { name: labels.en[1] })).toBeVisible();
});

test("suggestions are absent while loading, on failure, and for new nonempty or short searches", async ({
  page,
}) => {
  let release!: () => void;
  const waiting = new Promise<void>((resolve) => (release = resolve));
  await page.route("**/api/v1/search?**", async (route) => {
    const url = new URL(route.request().url());
    const q = url.searchParams.get("q");
    if (q === "pending") {
      await waiting;
      return route.fulfill({ status: 503 });
    }
    if (q === "fail") return route.fulfill({ status: 503 });
    return route.fulfill({
      json: {
        data:
          q === "found"
            ? [
                {
                  name: "Found",
                  slug: "found",
                  operating_area: "duna",
                  available_languages: [],
                  vessel_type_name: "Ship",
                  identifier: null,
                  operator_name: null,
                },
              ]
            : [],
        meta: { has_more: false, area_hint: null },
      },
    });
  });
  await page.goto("/en/duna/kereses/?q=pending");
  await expect(page.locator("#search-feedback")).toHaveText("Searching…");
  await expect(page.locator("#search-empty-actions")).toBeHidden();
  release();
  await expect(page.locator("#search-feedback")).toContainText("unavailable");
  await expect(page.locator("#search-empty-actions")).toBeHidden();

  await page.goto("/en/duna/kereses/?q=missing");
  await expect(page.locator("#search-empty-actions")).toBeVisible();
  await page.getByRole("searchbox").fill("fail");
  await page.getByRole("search").getByRole("button").click();
  await expect(page.locator("#search-feedback")).toContainText("unavailable");
  await expect(page.locator("#search-empty-actions")).toBeHidden();
  await page.goBack();
  await expect(page.locator("#search-empty-actions")).toBeVisible();
  await page.getByRole("searchbox").fill("found");
  await page.getByRole("search").getByRole("button").click();
  await expect(page.locator("#search-results")).toContainText("Found");
  await expect(page.locator("#search-empty-actions")).toBeHidden();
  await page.goto("/en/duna/kereses/?q=x");
  await expect(page.locator("#search-feedback")).toHaveText(
    "Enter at least two characters.",
  );
  await expect(page.locator("#search-empty-actions")).toBeHidden();
});
