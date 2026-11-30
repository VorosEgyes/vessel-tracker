import { expect, test } from "@playwright/test";

const languages = ["hu", "en", "de"];
const areas = ["duna", "balaton"];
const sections = [
  "cikkek",
  "kikotok",
  "hajotipusok",
  "uzemeltetok",
  "zsilipek",
];
const areaLabels = {
  hu: ["Vízterület", "Válassz vízterületet"],
  en: ["Waterway", "Select a waterway"],
  de: ["Gewässer", "Gewässer auswählen"],
} as const;

test("neutral content headers require a waterway and preserve search and language", async ({
  page,
}) => {
  for (const lang of languages) {
    for (const section of sections) {
      await page.goto(`/${lang}/${section}/`);
      const form = page.getByRole("search");
      await expect(form).toHaveAttribute("action", `/${lang}/kereses/`);
      const select = form.locator('select[name="area"]');
      await expect(select).toHaveValue("");
      await expect(select).toHaveAttribute("required", "");
      const [label, placeholder] = areaLabels[lang as keyof typeof areaLabels];
      await expect(select).toHaveAccessibleName(label);
      await expect(select.locator('option[value=""]')).toHaveText(placeholder);
    }

    for (const area of areas) {
      await page.goto(`/${lang}/kikotok/`);
      const form = page.getByRole("search");
      await form.getByRole("searchbox").fill("Duna & 123");
      await form.getByRole("searchbox").press("Enter");
      await expect(page).toHaveURL(new RegExp(`/${lang}/kikotok/$`));
      await form.locator('select[name="area"]').selectOption(area);
      await form.getByRole("searchbox").press("Enter");
      await page.waitForURL(new RegExp(`/${lang}/${area}/kereses/\\?`));
      expect(new URL(page.url()).searchParams.get("q")).toBe("Duna & 123");
    }
  }
});

test("the neutral header search fits a narrow mobile viewport", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 720 });
  await page.goto("/de/kikotok/");
  const form = page.getByRole("search");
  for (const control of await form.locator("input, select, button").all()) {
    const box = await control.boundingBox();
    expect(box).not.toBeNull();
    expect(box!.x).toBeGreaterThanOrEqual(0);
    expect(box!.x + box!.width).toBeLessThanOrEqual(320);
  }
});

test("invalid or duplicate waterway cannot redirect", async ({ page }) => {
  for (const query of ["", "area=wrong", "area=duna&area=balaton"]) {
    await page.goto(`/hu/kereses/?${query}`);
    await expect(page.locator("#search-redirect-invalid")).toBeVisible();
    expect(new URL(page.url()).pathname).toBe("/hu/kereses/");
  }
});

test("an invalid waterway can be corrected without losing the search", async ({
  page,
}) => {
  await page.goto("/en/kereses/?area=wrong&q=Vessel+123");
  await expect(page.locator("#search-redirect-invalid")).toBeVisible();
  const form = page.getByRole("search");
  await expect(form.getByRole("searchbox")).toHaveValue("Vessel 123");
  await form.locator('select[name="area"]').selectOption("balaton");
  await form.getByRole("button").click();
  await page.waitForURL(/\/en\/balaton\/kereses\/\?/);
  expect(new URL(page.url()).searchParams.get("q")).toBe("Vessel 123");
});

test("neutral search preserves selection without JavaScript and explains the limitation", async ({
  browser,
  page,
}) => {
  // A JavaScript nelkuli hat navigacio a default idokeret alatt elcsuszhat.
  test.slow();
  await page.goto("/");
  const context = await browser.newContext({
    baseURL: new URL(page.url()).origin,
    javaScriptEnabled: false,
  });
  try {
    const visitor = await context.newPage();
    for (const lang of languages) {
      for (const area of areas) {
        await visitor.goto(`/${lang}/kikotok/`);
        const form = visitor.getByRole("search");
        await form.getByRole("searchbox").fill("87654321");
        await form.locator('select[name="area"]').selectOption(area);
        await form.getByRole("button").click();
        await visitor.waitForURL(new RegExp(`/${lang}/kereses/\\?`));
        const url = new URL(visitor.url());
        expect(url.searchParams.get("area")).toBe(area);
        expect(url.searchParams.get("q")).toBe("87654321");
        await expect(visitor.locator("#search-nojs")).toBeVisible();
        await expect(visitor.locator("#search-nojs")).toContainText(
          "JavaScript",
        );
      }
    }
  } finally {
    await context.close();
  }
});
