import type { Page } from "@playwright/test";

export const API = process.env.E2E_API_URL ?? "http://localhost:58000";
export const RECRUITER = { email: process.env.E2E_RECRUITER ?? "recruiter@demo.uz", password: process.env.E2E_PASSWORD ?? "demo-pass-2026" };
export const MANAGER = { email: process.env.E2E_MANAGER ?? "manager@demo.uz", password: RECRUITER.password };

/** Pin the UI language so selectors stay stable (the candidate side defaults to the job's language). */
export async function pinRussian(page: Page) {
  await page.addInitScript(() => localStorage.setItem("hiring.lang", JSON.stringify("ru")));
}

export async function signIn(page: Page, who = RECRUITER) {
  await pinRussian(page);
  await page.goto("/login");
  await page.getByLabel("Почта").fill(who.email);
  await page.getByLabel("Пароль").fill(who.password);
  await page.getByRole("button", { name: "Войти" }).click();
  await page.waitForURL("**/jobs");
}

async function api<T>(method: string, path: string, token?: string, body?: unknown, form?: FormData): Promise<T> {
  const headers: Record<string, string> = {};
  if (token) headers.authorization = `Bearer ${token}`;
  if (body !== undefined) headers["content-type"] = "application/json";
  const res = await fetch(API + path, { method, headers, body: form ?? (body !== undefined ? JSON.stringify(body) : undefined) });
  if (!res.ok) throw new Error(`${method} ${path}: ${res.status} ${await res.text()}`);
  return (await res.json()) as T;
}

export async function staffToken(who = RECRUITER) {
  return (await api<{ access_token: string }>("POST", "/api/v1/auth/login", undefined, who)).access_token;
}

export async function findJob(token: string, titlePart: string) {
  const jobs = await api<{ id: string; title: string }[]>("GET", "/api/v1/jobs", token);
  const job = jobs.find((j) => j.title.includes(titlePart));
  if (!job) throw new Error(`no job like "${titlePart}"; run npm run seed:demo first`);
  return job;
}

/**
 * A new applicant, invited: returns the invite path the recruiter would send.
 * Created through the recruiter's CSV import rather than the public apply
 * form, which is rate-limited per IP (SEC-24) and would trip on repeated runs.
 */
export async function freshInvite(titlePart: string, name = `E2E ${Date.now() % 100000}`) {
  const token = await staffToken();
  const job = await findJob(token, titlePart);
  const n = `${Date.now()}${Math.floor(Math.random() * 1000)}`;
  const form = new FormData();
  form.set("file", new File([`email,full_name\ne2e.${n}@example.uz,${name}\n`], "one.csv", { type: "text/csv" }));
  const [created] = await api<{ id: string }[]>("POST", `/api/v1/jobs/${job.id}/applications/import`, token, undefined, form);
  if (!created) throw new Error("import created no application");
  const invite = await api<{ link: string }>("POST", `/api/v1/applications/${created.id}/invites`, token);
  return { link: invite.link, applicationId: created.id, jobId: job.id };
}

export async function waitForGrade(applicationId: string, timeoutMs = 90_000) {
  const token = await staffToken();
  const until = Date.now() + timeoutMs;
  while (Date.now() < until) {
    const card = await api<{ run: { status: string } | null; session: { recording_status: string; effective_mode: string } | null }>(
      "GET",
      `/api/v1/applications/${applicationId}/scorecard`,
      token,
    );
    const graded = card.run && !["queued", "running"].includes(card.run.status);
    const recorded = !card.session || card.session.effective_mode === "text" || card.session.recording_status === "ready" || card.session.recording_status === "failed";
    if (graded && recorded) return card;
    await new Promise((r) => setTimeout(r, 1500));
  }
  throw new Error("grading did not finish in time");
}
