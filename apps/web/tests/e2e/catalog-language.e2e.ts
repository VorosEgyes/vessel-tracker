import { expect, test } from "@playwright/test";

test("catalog language changes retain filters after submit and history navigation", async ({
  page,
}) => {
  await page.goto("/hu/duna/hajok/");
  await page.locator('#filters input[name="q"]').fill("Browser");
  await page.locator("#filters button[type=submit]").click();
  await expect(page).toHaveURL(/q=Browser/);
  const english = page.locator(".languages").getByRole("link", { name: "EN" });
  await expect(english).toHaveAttribute("href", /q=Browser/);
  await english.click();
  await expect(page).toHaveURL(/\/en\/duna\/hajok\/\?q=Browser/);
  await expect(page.locator('#filters input[name="q"]')).toHaveValue("Browser");
  await page.goto("/en/duna/hajok/?q=Browser&page=2");
  await expect(
    page.locator(".languages").getByRole("link", { name: "DE" }),
  ).toHaveAttribute("href", /q=Browser&page=2/);
  await page.goBack();
  await expect(
    page.locator(".languages").getByRole("link", { name: "DE" }),
  ).toHaveAttribute("href", /q=Browser/);
});

test("clearing filters restores the same waterway and default sort", async ({
  page,
}) => {
  await page.goto("/en/duna/hajok/?q=Browser&sort=type&order=desc&page=2");
  await expect(page.locator('#filters input[name="q"]')).toHaveValue("Browser");
  const typeHeader = page.locator('th:has(button[data-sort-key="type"])');
  const nameHeader = page.locator('th:has(button[data-sort-key="name"])');
  await expect(typeHeader).toHaveAttribute("aria-sort", "descending");
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(page).toHaveURL(/\/en\/duna\/hajok\/$/);
  await expect(page.locator('#filters input[name="q"]')).toBeEmpty();
  await expect(page.locator('#filters select[name="sort"]')).toHaveCount(0);
  await expect(nameHeader).toHaveAttribute("aria-sort", "ascending");
  await expect(nameHeader.locator(".sort-indicator")).toHaveText("↑");
  await expect(typeHeader).toHaveAttribute("aria-sort", "none");
  await expect(typeHeader.locator(".sort-indicator")).toHaveText("↕");
});
