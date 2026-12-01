import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { CandidateShell } from "./CandidateShell";

export type EndKind = "completed" | "budget_exhausted" | "candidate_left" | "aborted_by_recruiter" | "timeout" | "technical" | "elsewhere";

/** No blame, what happens next, and nothing about scores (EC rung R4/R5, Q-09). */
export function EndScreen({ kind, message }: { kind: EndKind; message?: string }) {
  const { t } = useTranslation();
  if (kind === "elsewhere") {
    return (
      <CandidateShell>
        <h1 className="mt-10 font-serif text-3xl font-medium">{t("room.elsewhere")}</h1>
      </CandidateShell>
    );
  }
  const key = kind;
  return (
    <CandidateShell>
      <div className="mt-10 flex flex-col gap-4">
        <svg viewBox="0 0 64 64" className="size-14" aria-hidden>
          <circle cx="32" cy="32" r="30" fill="#e9edde" />
          <path d="M20 33 l8 8 l16 -18" stroke="#5f6b43" strokeWidth="4" fill="none" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <h1 className="font-serif text-[2rem] font-medium leading-tight">{t(`end.${key}.title`)}</h1>
        <p className="text-lg leading-relaxed text-ink-soft">{kind === "aborted_by_recruiter" && message ? message : t(`end.${key}.lead`)}</p>
        {kind === "aborted_by_recruiter" && message && <p className="text-ink-soft">{t("end.aborted_by_recruiter.lead")}</p>}
        <Link to="/status" className="mt-4 w-fit text-rose-deep underline-offset-4 hover:underline">
          {t("end.status")}
        </Link>
      </div>
    </CandidateShell>
  );
}
