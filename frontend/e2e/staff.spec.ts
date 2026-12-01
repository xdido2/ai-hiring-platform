import { expect, test } from "@playwright/test";
import { MANAGER, signIn } from "./helpers";

test.describe("recruiter portal", () => {
  test("create a job with a rubric, activate it and publish (FR-B-01, FR-B-02)", async ({ page }) => {
    await signIn(page);
    await page.getByRole("link", { name: "Новая вакансия" }).click();
    const title = `E2E вакансия ${Date.now() % 100000}`;
    await page.getByLabel("Название").fill(title);
    await page.getByRole("radio", { name: "Текст" }).check({ force: true });
    await page.getByRole("button", { name: "Новая вакансия" }).click();
    await expect(page).toHaveURL(/\/rubric$/);

    await page.getByRole("button", { name: "Составить рубрику" }).click();
    const titles = page.getByLabel("Что проверяем");
    const weights = page.getByLabel("Вес, %");
    await titles.nth(0).fill("SQL");
    await weights.nth(0).fill("40");
    await titles.nth(1).fill("Статистика");
    await weights.nth(1).fill("40");
    await titles.nth(2).fill("Коммуникация");
    await weights.nth(2).fill("10");
    await expect(page.getByText("Не хватает 10.00%")).toBeVisible();
    await weights.nth(2).fill("20");
    await expect(page.getByText("Сходится")).toBeVisible();
    await page.getByRole("button", { name: "Сохранить черновик" }).click();
    await page.getByRole("button", { name: "Сделать активной" }).click();
    await expect(page.getByText("Рубрика активна")).toBeVisible();

    await page.getByRole("button", { name: "Опубликовать" }).click();
    await expect(page.getByText("Открыта").first()).toBeVisible();
  });

  test("150 candidates page through the server, not the browser (FR-G-01)", async ({ page }) => {
    await signIn(page);
    await page.getByRole("link", { name: "Backend-dasturchi (Python)" }).first().click();
    const rows = page.locator("tbody tr");
    await expect(rows).toHaveCount(25);
    await page.getByRole("button", { name: "Показать ещё" }).click();
    await expect(rows).toHaveCount(50);
  });

  test("a hiring manager reads but cannot edit (FR-A-05)", async ({ page }) => {
    await signIn(page, MANAGER);
    await expect(page.getByRole("link", { name: "Новая вакансия" })).toHaveCount(0);
    await page.getByRole("link", { name: "Backend-dasturchi (Python)" }).first().click();
    await expect(page.getByRole("button", { name: "Поставить на паузу" })).toHaveCount(0);
    await page.getByRole("link", { name: "Рубрика" }).click();
    await expect(page.getByLabel("Что проверяем").first()).toBeDisabled();
  });
});
