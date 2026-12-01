import { expect, test } from "@playwright/test";
import { freshInvite, pinRussian } from "./helpers";

test.describe("candidate", () => {
  test.beforeEach(async ({ page }) => pinRussian(page));

  test("invite token leaves the address bar; consent names the processor (FR-C-07)", async ({ page }) => {
    const { link } = await freshInvite("Аналитик");
    await page.goto(link);
    await expect(page).toHaveURL(/\/interview$/);
    await page.getByRole("button", { name: "Продолжить" }).click();
    await expect(page.getByText(/Zehnmind/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Начать интервью" })).toBeDisabled();
  });

  test("text interview survives a reload mid-way and reaches the end (FR-D-06, FR-D-12)", async ({ page }) => {
    const { link } = await freshInvite("Аналитик");
    await page.goto(link);
    await page.getByRole("button", { name: "Продолжить" }).click();
    await page.getByRole("checkbox").click();
    await page.getByRole("button", { name: "Начать интервью" }).click();

    const box = page.getByRole("textbox", { name: "Ваш ответ…" });
    const send = page.getByRole("button", { name: "Отправить" });
    const answer = async (text: string) => {
      await expect(page.getByText("Ваша очередь")).toBeVisible({ timeout: 30_000 });
      await box.fill(text);
      await send.click();
    };

    await answer("Считаю удержание по когортам через оконные функции.");
    // Wait for the next question: only then is the answer committed server-side.
    await expect(page.getByText("Ваша очередь")).toBeVisible({ timeout: 30_000 });

    // Kill the tab's state: reload, then rejoin the same session.
    await page.reload();
    await page.getByRole("button", { name: "Продолжить интервью" }).click();
    await expect(page.getByText("Считаю удержание по когортам через оконные функции.")).toHaveCount(1);
    const firstQuestion = page.locator("li p").filter({ hasText: "Hello, I am the AI interviewer" });
    await expect(firstQuestion).toHaveCount(1);

    // Answer until the server ends it: wait for whichever comes first, our turn or the end screen.
    const end = page.getByRole("heading", { name: /завершено|вышло|завершили/ });
    for (let i = 0; i < 14; i++) {
      await expect(page.getByText("Ваша очередь").or(end)).toBeVisible({ timeout: 30_000 });
      if (await end.isVisible()) break;
      await box.fill(`Ответ номер ${i + 2}.`);
      await send.click({ timeout: 5000 }).catch(() => {}); // the room may close right after the last answer
    }
    await expect(end).toBeVisible({ timeout: 30_000 });
  });

  test("voice interview: device check, the room, ending it (FR-D-01, FR-D-11)", async ({ page }) => {
    const { link } = await freshInvite("Backend");
    await page.goto(link);
    await page.getByRole("button", { name: "Продолжить" }).click();
    await page.getByRole("button", { name: "Разрешить микрофон" }).click();
    await expect(page.getByText("Слышим вас")).toBeVisible({ timeout: 20_000 });
    await page.getByRole("button", { name: "Проверить звук" }).click();
    await page.getByRole("button", { name: "Я слышу сигнал" }).click();
    await page.getByRole("button", { name: "Всё работает" }).click();
    await page.getByRole("checkbox").click();

    const sockets: string[] = [];
    page.on("websocket", (ws) => ws.on("framereceived", (f) => typeof f.payload === "string" && sockets.push(JSON.parse(f.payload).type)));
    await page.getByRole("button", { name: "Начать интервью" }).click();

    await expect(page.getByText("AI-интервьюер").first()).toBeVisible();
    await expect.poll(() => sockets.includes("turn_committed"), { timeout: 45_000 }).toBe(true);
    expect(sockets.filter((t) => t === "ready")).toHaveLength(1); // one socket, one session

    await page.getByRole("button", { name: "Завершить" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Завершить" }).click();
    await expect(page.getByRole("heading", { name: "Вы завершили интервью" })).toBeVisible({ timeout: 30_000 });
  });
});
