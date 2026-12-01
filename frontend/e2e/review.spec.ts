import { expect, test } from "@playwright/test";
import { freshInvite, pinRussian, signIn, waitForGrade } from "./helpers";

test("review an interview: quote finds its moment, override keeps the AI verdict, decision is audited (FR-G-03, FR-F-02, FR-F-01)", async ({ page, browser }) => {
  // A fresh interview, taken in text by a second browser context (deterministic on fakes).
  const { link, applicationId } = await freshInvite("Backend", "Review Candidate");
  const candidate = await browser.newContext({ permissions: ["microphone"] });
  const room = await candidate.newPage();
  await pinRussian(room);
  await room.goto(link);
  await room.getByRole("radio", { name: "Текст" }).click();
  await room.getByRole("button", { name: "Продолжить" }).click();
  await room.getByRole("checkbox").click();
  await room.getByRole("button", { name: "Начать интервью" }).click();
  for (let i = 0; i < 14; i++) {
    if (await room.getByRole("heading", { name: /завершено|вышло/ }).count()) break;
    try {
      await expect(room.getByText("Ваша очередь")).toBeVisible({ timeout: 20_000 });
    } catch {
      break;
    }
    await room.getByRole("textbox", { name: "Ваш ответ…" }).fill("Я пять лет работаю с Python и PostgreSQL, пишу асинхронные сервисы на FastAPI.");
    await room.getByRole("button", { name: "Отправить" }).click();
  }
  await candidate.close();
  await waitForGrade(applicationId);

  await signIn(page);
  await page.goto(`/applications/${applicationId}`);
  await expect(page.getByRole("heading", { name: "Критерии" })).toBeVisible();

  // Quote -> transcript turn (a typed interview has no audio, so it focuses the line).
  const quote = page.getByRole("button", { name: /Показать в транскрипте|Прослушать с/ }).first();
  await quote.click();
  await expect(page.locator("li button.ring-2")).toHaveCount(1);

  // Override: AI verdict stays visible next to the team's.
  await page.getByRole("button", { name: "Изменить вердикт" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("radio").nth(2).click();
  await dialog.getByLabel("Почему вы не согласны").fill("В ответе нет примера из продакшена.");
  await dialog.getByRole("button", { name: "Сохранить" }).click();
  await expect(page.getByText("Решение команды:").first()).toBeVisible();
  await expect(page.getByText("AI:").first()).toBeVisible();

  // Decision with a reason, then the audit trail shows it.
  await page.getByRole("radio", { name: "В шорт-лист" }).click();
  await page.getByLabel("Причина").fill("Сильные ответы по PostgreSQL.");
  await page.getByRole("button", { name: "Записать решение" }).click();
  await expect(page.getByText("В шорт-листе").first()).toBeVisible();
  await page.getByRole("button", { name: "Журнал действий" }).click();
  await expect(page.getByRole("dialog").getByText("Изменена стадия")).toBeVisible();
});
