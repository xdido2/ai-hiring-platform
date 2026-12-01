/**
 * Demo data through the public API only (no database access), so it works
 * against any backend that honours the contract:
 *   - two jobs (Uzbek voice, Russian text) with active rubrics and materials;
 *   - candidates who applied with a CV, some invited, three who took a full
 *     text interview over the real WebSocket (one with a disconnect/rejoin),
 *     graded by the worker;
 *   - 150 imported candidates, to show server-side paging (FR-G-01).
 *
 *   npm run seed:demo -- --api http://localhost:58000 --email recruiter@demo.uz --password demo-pass-2026
 */

const args = new Map<string, string>();
for (let i = 2; i < process.argv.length; i += 2) args.set(process.argv[i]!.replace(/^--/, ""), process.argv[i + 1] ?? "");
const API = args.get("api") ?? "http://localhost:58000";
const EMAIL = args.get("email") ?? "recruiter@demo.uz";
const PASSWORD = args.get("password") ?? "demo-pass-2026";
const BULK = Number(args.get("bulk") ?? 150);

let token = "";

async function call<T>(method: string, path: string, body?: unknown, form?: FormData): Promise<T> {
  const headers: Record<string, string> = {};
  if (token && !path.startsWith("/candidate")) headers.authorization = `Bearer ${token}`;
  if (body !== undefined) headers["content-type"] = "application/json";
  const res = await fetch(API + path, { method, headers, body: form ?? (body !== undefined ? JSON.stringify(body) : undefined) });
  const text = await res.text();
  if (!res.ok) throw new Error(`${method} ${path} -> ${res.status} ${text}`);
  return (text ? JSON.parse(text) : undefined) as T;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

function textFile(name: string, content: string, type = "text/plain") {
  return new File([content], name, { type });
}

// ------------------------------------------------------------------ content

const JOBS = [
  {
    job: {
      title: "Backend-dasturchi (Python)",
      description:
        "FastAPI va PostgreSQL bilan ishlaydigan jamoaga backend-dasturchi kerak. Asinxron API, migratsiyalar, kuzatuv va testlar.",
      interview_language: "uz",
      interview_mode: "voice",
      interviewer_voice_id: "sevara",
      interviewer_persona: "Samimiy, qisqa, jargonsiz",
      max_turns: 10,
      max_duration_sec: 1200,
    },
    criteria: [
      { code: "python_async", title: "Asinxron Python va FastAPI", kind: "required_skill", weight: "0.3500", probe_hint: "Real loyihadan misol soʻrash" },
      { code: "postgres", title: "PostgreSQL: indekslar va migratsiyalar", kind: "required_skill", weight: "0.3500" },
      { code: "testing", title: "Testlar va CI", kind: "must_check_topic", weight: "0.3000" },
      { code: "blame", title: "Xatolar uchun boshqalarni ayblash", kind: "red_flag", weight: "0.0100" },
    ],
    reference:
      "Jamoa standartlari.\n\nBarcha API FastAPI asosida, Pydantic v2 sxemalari bilan yoziladi. Maʼlumotlar bazasi PostgreSQL 17, migratsiyalar Alembic orqali.\n\nHar bir oʻzgarish testlar bilan birga keladi: pytest, integratsiya testlari haqiqiy PostgreSQLda. CI har bir pull requestda ishga tushadi.\n\nIndekslar EXPLAIN ANALYZE natijasiga qarab qoʻshiladi. Uzoq migratsiyalar bosqichma-bosqich, qulflarsiz bajariladi.",
  },
  {
    job: {
      title: "Аналитик данных",
      description: "Ищем аналитика: SQL, продуктовые метрики, A/B-тесты. Работа с командой продукта.",
      interview_language: "ru",
      interview_mode: "text",
      max_turns: 8,
      max_duration_sec: 900,
    },
    criteria: [
      { code: "sql", title: "SQL и оконные функции", kind: "required_skill", weight: "0.4000" },
      { code: "ab_tests", title: "A/B-тесты и статистика", kind: "required_skill", weight: "0.4000" },
      { code: "communication", title: "Объясняет выводы продукту", kind: "must_check_topic", weight: "0.2000" },
    ],
    reference:
      "Метрики продукта.\n\nОсновные метрики: удержание на 7 и 30 день, конверсия в оплату, средний чек. A/B-тесты считаем с поправкой на множественные сравнения, минимальная длительность две недели.",
  },
] as const;

const PEOPLE = [
  { name: "Aziza Rahimova", email: "aziza.rahimova@example.uz", years: 6, skills: "Python, FastAPI, asyncio, PostgreSQL, Alembic, Docker, pytest" },
  { name: "Bekzod Tursunov", email: "bekzod.tursunov@example.uz", years: 4, skills: "Python, Django, PostgreSQL, Celery, Redis" },
  { name: "Malika Yusupova", email: "malika.yusupova@example.uz", years: 8, skills: "Python, FastAPI, Kafka, PostgreSQL, Kubernetes" },
  { name: "Jasur Abdullayev", email: "jasur.abdullayev@example.uz", years: 2, skills: "Python, Flask, SQLite, unittest" },
  { name: "Nilufar Karimova", email: "nilufar.karimova@example.uz", years: 5, skills: "Go, Python, PostgreSQL, gRPC" },
  { name: "Sardor Mirzayev", email: "sardor.mirzayev@example.uz", years: 3, skills: "Python, FastAPI, MongoDB, pytest" },
];

const ANALYSTS = [
  { name: "Ольга Ким", email: "olga.kim@example.uz", years: 4, skills: "SQL, Python, pandas, A/B-тесты, Tableau" },
  { name: "Тимур Хасанов", email: "timur.khasanov@example.uz", years: 2, skills: "SQL, Excel, Power BI" },
  { name: "Дина Сафарова", email: "dina.safarova@example.uz", years: 6, skills: "SQL, R, статистика, A/B-тесты, dbt" },
];

const ANSWERS: Record<string, string[]> = {
  uz: [
    "Salom! Men oxirgi loyihamda FastAPI asosida toʻlov xizmatini yozdim, u kuniga yuz mingdan ortiq soʻrovni asinxron qayta ishlardi.",
    "PostgreSQLda sekin soʻrovni EXPLAIN ANALYZE bilan topdik va qisman indeks qoʻshdik, javob vaqti 800 dan 40 millisekundgacha tushdi.",
    "Migratsiyalarni Alembic orqali bosqichma-bosqich qilamiz: avval ustun qoʻshamiz, keyin maʼlumotni koʻchiramiz, oxirida eski ustunni olib tashlaymiz.",
    "Har bir pull requestda pytest ishga tushadi, integratsiya testlari haqiqiy PostgreSQL konteynerida ishlaydi.",
    "Xato boʻlsa, avval oʻzimning qismimni tekshiraman va jamoaga nima oʻrganganimni yozib qoldiraman.",
    "Savolim yoʻq, rahmat!",
  ],
  ru: [
    "Здравствуйте! Последние два года я считаю продуктовые метрики в финтехе: удержание, конверсию и LTV.",
    "Для удержания по когортам использую оконные функции: ROW_NUMBER и LAG по пользователю и дате первого платежа.",
    "A/B-тест запускали на две недели, мощность считали заранее, а для нескольких метрик применяли поправку Холма.",
    "Выводы показываю продукту на одном слайде: что изменилось, насколько мы уверены и что предлагаю сделать.",
    "Вопросов нет, спасибо!",
  ],
};

// ------------------------------------------------------------------ interview over the socket

function interview(sessionToken: string, lang: "uz" | "ru", { dropAfter }: { dropAfter?: number } = {}): Promise<"ended" | "dropped"> {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(API.replace(/^http/, "ws") + "/ws/interview");
    let answered = 0;
    let closing = false;
    const answers = ANSWERS[lang]!;
    const timer = setTimeout(() => {
      ws.close();
      reject(new Error("interview timed out"));
    }, 120_000);
    ws.onopen = () => ws.send(JSON.stringify({ type: "auth", token: sessionToken }));
    ws.onmessage = (ev) => {
      if (typeof ev.data !== "string") return;
      const msg = JSON.parse(ev.data) as { type: string; kind?: string; reason?: string };
      if (msg.type === "ready") ws.send(JSON.stringify({ type: "start", sample_rate: 16000 }));
      if (msg.type === "utterance_start") closing = msg.kind === "closing";
      if (msg.type === "utterance_end" && !closing) {
        if (dropAfter !== undefined && answered >= dropAfter) {
          clearTimeout(timer);
          ws.close();
          resolve("dropped");
          return;
        }
        const answer = answers[Math.min(answered, answers.length - 1)]!;
        answered += 1;
        setTimeout(() => ws.send(JSON.stringify({ type: "text_answer", text: answer })), 150);
      }
      if (msg.type === "ended") {
        clearTimeout(timer);
        resolve("ended");
      }
    };
    ws.onclose = (ev) => {
      if (ev.code === 4409) {
        clearTimeout(timer);
        setTimeout(() => interview(sessionToken, lang, { dropAfter }).then(resolve, reject), 300);
      }
    };
    ws.onerror = () => {
      /* onclose follows */
    };
  });
}

async function waitFor<T>(fn: () => Promise<T | null>, ms = 90_000): Promise<T | null> {
  const until = Date.now() + ms;
  while (Date.now() < until) {
    const v = await fn();
    if (v) return v;
    await sleep(1500);
  }
  return null;
}

// ------------------------------------------------------------------ main

/** Spend guard: the seed runs several interviews; on real providers that costs gateway budget. */
async function assertFakeProviders() {
  if (args.has("allow-live")) return;
  const { execFileSync } = await import("node:child_process");
  for (const name of ["hiring-api-1", "hiring-worker-1"]) {
    let env: string;
    try {
      env = execFileSync("docker", ["inspect", name, "--format", "{{range .Config.Env}}{{println .}}{{end}}"]).toString();
    } catch {
      continue; // not the local compose stack: the caller knows what they point at
    }
    const live = env.split("\n").filter((l) => /^(LLM|STT|TTS|EMBEDDINGS|RERANKER)_PROVIDER=/.test(l) && !l.endsWith("=fake"));
    if (live.length) throw new Error(`${name} uses real providers (${live.join(", ")}); restart it with docker-compose.fake.yml or pass --allow-live 1`);
  }
}

async function main() {
  await assertFakeProviders();
  const login = await call<{ access_token: string }>("POST", "/api/v1/auth/login", { email: EMAIL, password: PASSWORD });
  token = login.access_token;
  console.log(`signed in as ${EMAIL}`);

  for (const [jobIndex, spec] of JOBS.entries()) {
    const job = await call<{ id: string; title: string }>("POST", "/api/v1/jobs", spec.job);
    const rubric = await call<{ id: string }>("POST", `/api/v1/jobs/${job.id}/rubrics`, {
      pass_threshold: "0.7000",
      scoring_notes: null,
      criteria: spec.criteria.map((c, i) => ({ ...c, max_score: 5, order_index: i })),
    });
    await call("POST", `/api/v1/rubrics/${rubric.id}/activate`);
    await call("POST", `/api/v1/jobs/${job.id}/transitions`, { status: "open" });
    const form = new FormData();
    form.set("file", textFile(jobIndex === 0 ? "jamoa-standartlari.txt" : "metriki-produkta.txt", spec.reference));
    form.set("kind", "reference");
    form.set("trust_level", "trusted");
    await call("POST", `/api/v1/jobs/${job.id}/documents`, undefined, form);
    console.log(`job "${job.title}" open`);

    const people = jobIndex === 0 ? PEOPLE : ANALYSTS;
    const lang = spec.job.interview_language as "uz" | "ru";
    const applications: string[] = [];
    for (const p of people) {
      const cv = `${p.name}\n${p.email}\n\nTajriba: ${p.years} yil.\nKoʻnikmalar: ${p.skills}.\n\nLoyihalar: toʻlov xizmati, analitika paneli, ichki API.`;
      const f = new FormData();
      f.set("job_id", job.id);
      f.set("email", p.email);
      f.set("full_name", p.name);
      f.set("cv", textFile(`${p.name.split(" ")[0]}-cv.txt`, cv));
      const receipt = await call<{ application_id: string }>("POST", "/candidate/applications", undefined, f);
      applications.push(receipt.application_id);
    }
    console.log(`  ${applications.length} applications`);

    // Wait for CV analysis so invites see a parsed profile.
    await sleep(3000);

    const interviewed = jobIndex === 0 ? 3 : 2;
    for (const [i, appId] of applications.entries()) {
      if (i >= interviewed + 1) break;
      const issued = await call<{ token: string }>("POST", `/api/v1/applications/${appId}/invites`);
      if (i === interviewed) {
        console.log(`  invite for the next candidate: ${API.replace("58000", "5173")}/interview/${issued.token}`);
        continue;
      }
      const started = await call<{ session_token: string }>("POST", "/candidate/sessions", { token: issued.token, consent: true, mode: "text" });
      if (i === 0) {
        await interview(started.session_token, lang, { dropAfter: 2 });
        await sleep(800);
        const again = await call<{ session_token: string }>("POST", "/candidate/sessions", { token: issued.token, consent: true, mode: "text" });
        await interview(again.session_token, lang);
      } else {
        await interview(started.session_token, lang);
      }
      const card = await waitFor(async () => {
        const c = await call<{ run: { status: string; run_id: string; recommendation: string | null } | null }>(
          "GET",
          `/api/v1/applications/${appId}/scorecard`,
        );
        return c.run && !["queued", "running"].includes(c.run.status) ? c : null;
      });
      console.log(`  interview ${i + 1}: ${card?.run?.status ?? "not graded yet"}`);
      if (i === 1 && card?.run && card.run.status === "succeeded") {
        const decision = card.run.recommendation === "advance" || card.run.recommendation === "reject" ? "approve_ai" : "shortlist";
        await call("POST", `/api/v1/applications/${appId}/decision`, {
          decision,
          reason: "Ishonchli javoblar va tasdiqlangan iqtiboslar.",
          grading_run_id: card.run.run_id,
        });
      }
    }

    if (jobIndex === 0 && BULK > 0) {
      const first = ["Akmal", "Dilshod", "Gulnora", "Kamola", "Lola", "Rustam", "Sherzod", "Umida", "Farrux", "Zarina"];
      const last = ["Aliyev", "Qodirova", "Ergashev", "Sobirova", "Nazarov", "Hamidova", "Islomov", "Tojiyeva"];
      const rows = ["email,full_name"];
      for (let i = 0; i < BULK; i++) {
        const name = `${first[i % first.length]} ${last[(i * 7) % last.length]}`;
        rows.push(`import.${i}@example.uz,${name}`);
      }
      const f = new FormData();
      f.set("file", textFile("candidates.csv", rows.join("\n"), "text/csv"));
      const created = await call<unknown[]>("POST", `/api/v1/jobs/${job.id}/applications/import`, undefined, f);
      console.log(`  imported ${created.length} candidates`);
    }
  }

  const conversation = await call<{ id: string }>("POST", "/api/v1/assistant/conversations", { title: "Kim PostgreSQL bilan ishlagan?" });
  await call("POST", `/api/v1/assistant/conversations/${conversation.id}/messages`, {
    question: "Kim PostgreSQL migratsiyalarini productionda qilgan?",
  });
  console.log("assistant conversation created");
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
