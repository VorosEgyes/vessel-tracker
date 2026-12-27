import { expect, test } from "@playwright/test";

/**
 * **A KÉPGALÉRIA** (a `0039` bővítés) -> **a fő kép a hero-ban**, **két
 * galéria bélyegkép a fő oldalon** -> **a képekre kattintva a kép-néző
 * megnyílik** -> **a három kép lapozással nézhető**.
 */

test("the vessel detail shows the main photo and the gallery", async ({
  page,
}) => {
  await page.goto("/hu/hajos/browser-test-vessel/");
  // **A FŐ KÉP** (a pozíció 1) -> **a hero-ban** -> **a kép gombban van**.
  const main = page.locator(".vessel-photo__open");
  await expect(main).toHaveCount(1);
  await expect(main.locator("img")).toHaveAttribute(
    "src",
    /\/api\/v1\/vessels\/\d+\/photos\/\d+\?v=/,
  );
  // **A GALÉRIA** -> **a két további kép bélyegképe**.
  const thumbs = page.locator(".vessel-gallery__item");
  await expect(thumbs).toHaveCount(2);
  // **A BÉLYEGKÉP GOMB NÉVE** -> **a kép dekoratív** (üres `alt`) ->
  // **a gombnak saját neve kell** (a WCAG 2.1 A).
  await expect(thumbs.first()).toHaveAttribute("aria-label", /2/);
  // **A FORRÁS LINK** -> **a nyers URL nem szöveg**.
  await expect(page.locator("[data-photo-source]")).toHaveAttribute(
    "href",
    /https?:\/\//,
  );
});

test("both vessel views place the title above the photo and the photo beside the desktop facts", async ({
  page,
}) => {
  await page.goto("/hu/hajos/browser-test-vessel/");
  const id = await page
    .locator("[data-vessel-id]")
    .getAttribute("data-vessel-id");
  for (const path of [
    "/hu/hajos/browser-test-vessel/",
    `/hu/hajoadatlap/?id=${id}`,
  ]) {
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.goto(path);
    const photo = page.locator(".vessel-photo__open");
    const name = page.locator(".vessel-hero__name");
    const facts = page.locator(".vessel-facts");
    await expect(photo).toBeVisible();
    const desktop = (await photo.boundingBox())!;
    const titleBox = (await name.boundingBox())!;
    expect(desktop.width).toBeGreaterThan(480);
    expect(titleBox.y + titleBox.height).toBeLessThan(desktop.y);
    expect(desktop.x + desktop.width).toBeLessThanOrEqual(
      (await facts.boundingBox())!.x,
    );

    await page.setViewportSize({ width: 390, height: 844 });
    const mobile = (await photo.boundingBox())!;
    const heading = (await name.boundingBox())!;
    expect(mobile.y).toBeGreaterThan(heading.y + heading.height);
    expect(mobile.y + mobile.height).toBeLessThan(
      (await facts.boundingBox())!.y,
    );
    await expect(page.locator(".vessel-identifiers")).toBeVisible();
    await expect(page.locator(".vessel-identifiers")).toContainText("87654321");
    await expect(page.locator(".vessel-history p")).toHaveCount(2);
    await name.evaluate((element) => {
      element.textContent =
        "Ferencz Ferdinánd főherczeg és egy rendkívül hosszú hajónév";
    });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(390);
  }
});

test("the photo viewer pages through the three photos", async ({ page }) => {
  await page.goto("/hu/hajos/browser-test-vessel/");
  const viewer = page.locator("[data-photo-lightbox]");
  await expect(viewer).toBeHidden();
  // **A KATTINTÁS** -> **a kép-néző megnyílik** -> **az első kép**.
  await page.locator(".vessel-photo__open").click();
  await expect(viewer).toBeVisible();
  await expect(page.locator("[data-lightbox-counter]")).toHaveText("1 / 3");
  // **A LAPOZÁS** -> **a következő kép** -> **a harmadik** -> **az első
  // (körbejárás)**.
  await page.locator("[data-lightbox-next]").click();
  await expect(page.locator("[data-lightbox-counter]")).toHaveText("2 / 3");
  await page.locator("[data-lightbox-next]").click();
  await expect(page.locator("[data-lightbox-counter]")).toHaveText("3 / 3");
  await page.locator("[data-lightbox-next]").click();
  await expect(page.locator("[data-lightbox-counter]")).toHaveText("1 / 3");
  await page.locator("[data-lightbox-prev]").click();
  await expect(page.locator("[data-lightbox-counter]")).toHaveText("3 / 3");
  // **A BILLENTYŰK** -> **a bal és a jobb nyíl lapoz**.
  await page.keyboard.press("ArrowRight");
  await expect(page.locator("[data-lightbox-counter]")).toHaveText("1 / 3");
  // **A GALÉRIA BÉLYEGKÉPJÉRE KATTINTVA** -> **a második kép** nyílik meg
  // (**a bélyegkép a fő kép után indul** -> **az első bélyegkép a 2. kép**).
  await page.keyboard.press("Escape");
  await expect(viewer).toBeHidden();
  await page.locator(".vessel-gallery__item").nth(0).click();
  await expect(viewer).toBeVisible();
  await expect(page.locator("[data-lightbox-counter]")).toHaveText("2 / 3");
  // **A BEZÁRÁS** -> **a dialógus bezárul**.
  await page.locator("[data-lightbox-close]").click();
  await expect(viewer).toBeHidden();
});
