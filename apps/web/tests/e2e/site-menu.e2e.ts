import { expect, test } from "@playwright/test";

test("the hamburger menu opens with the public section links", async ({
  page,
}) => {
  await page.goto("/hu/duna/hajok/");
  const menu = page.locator("[data-site-menu]");
  const toggle = menu.locator("summary");
  const panel = menu.locator(".site-menu__panel");
  await expect(toggle).toBeVisible();
  await expect(panel).toBeHidden();

  await toggle.click();
  await expect(panel).toBeVisible();
  for (const [name, href] of [
    ["Hajókatalógus", "/hu/duna/hajok/"],
    ["AIS vevő", "/hu/ais-vevo/"],
    ["Hajótípusok", "/hu/hajotipusok/"],
    ["Észrevétel", "/hu/visszajelzes/"],
    ["Az oldalról", "/hu/about/"],
  ] as const) {
    await expect(panel.getByRole("link", { name })).toHaveAttribute(
      "href",
      href,
    );
  }
  await expect(panel.getByRole("link", { name: "Üzemeltetők" })).toHaveCount(0);
  await expect(panel.getByRole("link", { name: "Adatforrások" })).toHaveCount(
    0,
  );

  await page.keyboard.press("Escape");
  await expect(panel).toBeHidden();

  await toggle.click();
  await expect(panel).toBeVisible();
  await panel.getByRole("link", { name: "Az oldalról" }).click();
  await page.waitForURL(/\/hu\/about\/$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Mi ez az oldal?",
  );
  await expect(
    page.getByText("Licenc – csak magáncélú felhasználás"),
  ).toBeVisible();
});

test("the hamburger menu closes when clicking outside and speaks English and German", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 720 });
  for (const [path, firstItem] of [
    ["/en/duna/hajok/", "Vessel catalogue"],
    ["/de/duna/hajok/", "Schiffskatalog"],
  ] as const) {
    await page.goto(path);
    const menu = page.locator("[data-site-menu]");
    const toggle = menu.locator("summary");
    const panel = menu.locator(".site-menu__panel");
    await expect(toggle).toBeVisible();
    const box = await toggle.boundingBox();
    expect(box).not.toBeNull();
    expect(box!.x + box!.width).toBeLessThanOrEqual(360);
    await toggle.click();
    await expect(panel.getByRole("link", { name: firstItem })).toBeVisible();
    // 360 px-en a nyitott panel rálóg a tartalomra, ezért a menün kívüli,
    // szabad bal felső területre kattintunk a `<main>` felső margójára.
    const mainBox = await page.locator("main").boundingBox();
    expect(mainBox).not.toBeNull();
    await page.mouse.click(mainBox!.x + 4, mainBox!.y + 4);
    await expect(panel).toBeHidden();
  }
});
