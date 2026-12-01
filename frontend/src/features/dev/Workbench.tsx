import { Link } from "react-router";

interface Entry {
  to: string;
  title: string;
  note: string;
  ready: boolean;
}

// The list grows as screens land. Order follows the build plan.
const entries: Entry[] = [
  { to: "/login", title: "Вход для команды", note: "recruiter@demo.uz или manager@demo.uz, пароль demo-pass-2026", ready: true },
  { to: "/jobs", title: "Вакансии", note: "Список, создание, статусы, рубрика с версиями, материалы и проверка поиска", ready: true },
  { to: "/jobs", title: "Кандидаты и карточка кандидата", note: "Стадии со счётчиками, 150+ кандидатов, оценка, цитаты, решение, журнал", ready: true },
  { to: "/dev/avatar", title: "Интервьюер (2D)", note: "Губы по звуку, моргание, кивки, жесты руками", ready: true },
  { to: "/interview", title: "Путь кандидата и комната интервью", note: "Ссылку-приглашение выдаёт рекрутёр в карточке кандидата; голос и текст, возврат после обрыва", ready: true },
  { to: "/assistant", title: "Ассистент", note: "Вопросы по кандидатам с источниками, голосом и текстом", ready: true },
];

export function Workbench() {
  return (
    <main className="mx-auto max-w-3xl px-6 py-16">
      <h1 className="font-serif text-4xl font-medium tracking-tight">Мастерская</h1>
      <p className="mt-3 max-w-xl text-ink-soft">
        Здесь видно, какие экраны уже нарисованы. Страница существует только в режиме
        разработки и в сборку не попадает.
      </p>
      <ul className="mt-10 divide-y divide-line border-y border-line">
        {entries.map((e) => (
          <li key={e.to} className="flex items-baseline justify-between gap-6 py-4">
            <div>
              {e.ready ? (
                <Link to={e.to} className="text-lg font-medium text-rose-deep underline-offset-4 hover:underline">
                  {e.title}
                </Link>
              ) : (
                <span className="text-lg font-medium text-ink-faint">{e.title}</span>
              )}
              <p className="text-sm text-ink-soft">{e.note}</p>
            </div>
            <span
              className={
                e.ready
                  ? "rounded-full bg-olive-soft px-3 py-0.5 text-sm text-olive-deep"
                  : "rounded-full bg-sunken px-3 py-0.5 text-sm text-ink-faint"
              }
            >
              {e.ready ? "готово" : "в работе"}
            </span>
          </li>
        ))}
      </ul>
    </main>
  );
}
