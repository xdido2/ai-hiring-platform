import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { FileText, Play } from "lucide-react";
import { useRetryRun } from "@/api/staff";
import type { CriterionRow, Evidence, Scorecard as ScorecardData } from "@/api/types";
import { useCan } from "@/app/StaffLayout";
import { gradingTone } from "@/components/tones";
import { Button } from "@/components/ui/button";
import { Pill } from "@/components/ui/pill";
import { Spinner } from "@/components/ui/spinner";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { formatDate, formatMs, percent } from "@/lib/format";
import { useHasAudio, usePlayback } from "@/features/review-player/playback";
import { OverrideDialog } from "./OverrideDialog";
import { QuoteBadge, VerdictMark } from "./marks";

const ABNORMAL = new Set(["timeout", "error", "aborted_by_recruiter", "candidate_left"]);

/**
 * Criteria, verdicts and quotes first; summary and recommendation after
 * (FAIR-19). The verdict leads, not the number (FAIR-01).
 */
export function Scorecard({ data }: { data: ScorecardData }) {
  const { t } = useTranslation();
  const can = useCan();
  const retry = useRetryRun(data.application_id);
  const run = data.run;
  const session = data.session;

  if (!session) return <Notice>{t("scorecard.noSession")}</Notice>;

  return (
    <div className="flex flex-col gap-6">
      {session.end_reason && ABNORMAL.has(session.end_reason) && (
        <Notice tone="honey">{t("scorecard.abnormalEnd", { reason: t(`enums.endReason.${session.end_reason}`).toLowerCase() })}</Notice>
      )}
      {session.mode === "voice" && session.effective_mode === "text" && <Notice tone="sky">{t("application.sessions.modeChanged")}</Notice>}

      {!run ? (
        <Notice>{["completed", "abandoned"].includes(session.status) ? t("scorecard.noRun") : t(`enums.sessionStatus.${session.status}`)}</Notice>
      ) : run.status === "queued" || run.status === "running" ? (
        <Notice tone="sky">
          <Spinner className="size-3.5" />
          {t("scorecard.running")}
        </Notice>
      ) : run.status === "failed" ? (
        <Notice tone="clay">
          <span className="flex-1">{t("scorecard.failed", { error: run.error ?? "" })}</span>
          {can.write && (
            <Button
              size="sm"
              pending={retry.isPending}
              onClick={() =>
                retry.mutate(run.run_id, {
                  onSuccess: () => toast(t("scorecard.retried")),
                  onError: (err) => toast.error(errorText(t, err)),
                })
              }
            >
              {t("scorecard.retry")}
            </Button>
          )}
        </Notice>
      ) : null}

      {run && run.criteria.length > 0 && (
        <>
          {data.stale && <Notice tone="clay">{t("scorecard.stale")}</Notice>}
          {run.status === "awaiting_review" && <Notice tone="honey">{t("scorecard.awaitingReview")}</Notice>}

          <section aria-labelledby="criteria-h" className={cn(data.stale && "opacity-60")}>
            <div className="flex items-baseline justify-between">
              <h2 id="criteria-h" className="font-serif text-2xl font-medium">
                {t("scorecard.criteria")}
              </h2>
              <Pill tone={gradingTone[run.status]}>{t(`enums.grading.${run.status}`)}</Pill>
            </div>
            <ol className="mt-4 flex flex-col gap-3">
              {run.criteria.map((row) => (
                <CriterionCard key={row.score_id} appId={data.application_id} row={row} canOverride={can.decide && !data.stale} />
              ))}
            </ol>
          </section>

          {run.highlights.length > 0 && (
            <section className="grid gap-6 sm:grid-cols-2">
              {(["strength", "gap"] as const).map((kind) => {
                const items = run.highlights.filter((h) => h.kind === kind);
                return (
                  <div key={kind}>
                    <h3 className="text-sm font-medium">{kind === "strength" ? t("scorecard.strengths") : t("scorecard.gaps")}</h3>
                    <ul className="mt-2 flex flex-col gap-2">
                      {items.length === 0 && <li className="text-sm text-ink-faint">{t("common.none")}</li>}
                      {items.map((h, i) => (
                        <li key={i} className={cn("border-l-2 pl-3 text-[0.95rem] leading-relaxed", kind === "strength" ? "border-olive" : "border-clay")}>
                          {h.text}
                        </li>
                      ))}
                    </ul>
                  </div>
                );
              })}
            </section>
          )}

          <section className="grid gap-6 rounded-panel bg-surface p-5 sm:grid-cols-[1fr_auto]">
            <div>
              {run.summary && (
                <>
                  <h3 className="text-sm font-medium">{t("scorecard.summary")}</h3>
                  <p className="mt-1.5 leading-relaxed text-ink-soft">{run.summary}</p>
                </>
              )}
              {run.recommendation && (
                <p className="mt-4 text-sm">
                  <span className="text-ink-soft">{t("scorecard.recommendation")}: </span>
                  <span className="font-medium">{t(`enums.recommendation.${run.recommendation}`)}</span>
                  <span className="text-ink-faint"> {t("scorecard.recommendationHint")}</span>
                </p>
              )}
            </div>
            {run.overall_score !== null && (
              <div className="text-right">
                <div className="text-sm text-ink-soft">{t("scorecard.score")}</div>
                <div className="font-serif text-4xl tabular">{Math.round(Number(run.overall_score))}</div>
              </div>
            )}
            <p className="text-sm text-ink-faint sm:col-span-2">
              {t("scorecard.provenance", { model: run.llm_model ?? "—", prompt: run.prompt_version ?? "—", attempt: run.attempt })}
            </p>
          </section>
        </>
      )}
    </div>
  );
}

function Notice({ children, tone = "neutral" }: { children: React.ReactNode; tone?: "neutral" | "sky" | "honey" | "clay" }) {
  const tones = {
    neutral: "bg-sunken text-ink-soft",
    sky: "bg-sky-soft text-sky-deep",
    honey: "bg-honey-soft text-honey-deep",
    clay: "bg-clay-soft text-clay-deep",
  };
  return <div className={cn("flex items-center gap-3 rounded-panel px-5 py-3.5", tones[tone])}>{children}</div>;
}

function CriterionCard({ appId, row, canOverride }: { appId: string; row: CriterionRow; canOverride: boolean }) {
  const { t } = useTranslation();
  const isFlag = row.kind === "red_flag";
  return (
    <li className={cn("rounded-panel border bg-surface p-5", row.needs_review ? "border-honey" : "border-line")}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-[1.05rem] font-medium">{row.title}</h3>
          <p className="text-sm text-ink-soft">
            {t(`enums.kind.${row.kind}`)}
            {!isFlag && <span className="tabular">, {percent(row.weight)}</span>}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <VerdictMark verdict={row.ai_verdict} prefix={row.override ? `${t("scorecard.aiVerdict")}:` : undefined} />
          {row.override && <VerdictMark verdict={row.override.verdict} prefix={`${t("scorecard.yourVerdict")}:`} />}
        </div>
      </div>

      {row.override && (
        <p className="mt-3 rounded-field bg-rose-soft px-3 py-2 text-sm">
          {row.override.reason}
          <span className="text-ink-soft"> {t("scorecard.overrideBy", { who: row.override.reviewer, date: formatDate(row.override.created_at, true) })}</span>
        </p>
      )}

      {row.ai_verdict === "not_assessed" && <p className="mt-3 text-sm text-ink-soft">{t("scorecard.notAssessedNote")}</p>}
      {isFlag && row.ai_verdict === "met" && <p className="mt-3 text-sm text-clay-deep">{t("scorecard.redFlagNote")}</p>}

      {row.rationale && <p className="mt-3 leading-relaxed text-ink-soft">{row.rationale}</p>}

      {row.evidence.length > 0 && (
        <ul className="mt-4 flex flex-col gap-2.5">
          {row.evidence.map((e) => (
            <EvidenceQuote key={e.id} e={e} />
          ))}
        </ul>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-3">
        {row.needs_review && <Pill tone="honey">{t("scorecard.needsReview")}</Pill>}
        {row.confidence !== null && <span className="text-sm text-ink-faint">{t("scorecard.confidence", { value: percent(row.confidence) ?? "" })}</span>}
        {canOverride && (
          <div className="ml-auto">
            <OverrideDialog appId={appId} row={row} />
          </div>
        )}
      </div>
    </li>
  );
}

function EvidenceQuote({ e }: { e: Evidence }) {
  const { t } = useTranslation();
  const store = usePlayback();
  const audio = useHasAudio();
  const unverified = e.verification === "unverified";
  const fromTranscript = e.source === "transcript" && e.start_ms !== null;

  return (
    <li className={cn("rounded-field px-4 py-3", unverified ? "border border-dashed border-clay bg-clay-soft/40" : "bg-sunken")}>
      <blockquote className={cn("font-serif text-[1.02rem] italic leading-relaxed", unverified && "text-ink-soft line-through decoration-clay/50")}>
        «{e.quote}»
      </blockquote>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
        <QuoteBadge status={e.verification} score={e.match_score} />
        {fromTranscript ? (
          <button
            onClick={() => store.seek(e.start_ms!, { end: e.end_ms, turnIndex: e.turn_index })}
            className="inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-rose-deep hover:bg-rose-soft"
          >
            {audio && <Play className="size-3.5" />}
            {audio ? t("scorecard.playQuote", { time: formatMs(e.start_ms) }) : t("scorecard.showInTranscript")}
          </button>
        ) : (
          <span className="inline-flex items-center gap-1.5 text-ink-soft">
            <FileText className="size-3.5" />
            {e.source === "resume" ? t("scorecard.fromResume") : t("scorecard.fromDoc")}
            {e.page !== null && `, ${t("scorecard.page", { page: e.page })}`}
          </span>
        )}
      </div>
      {unverified && <p className="mt-1.5 text-sm text-clay-deep">{t("scorecard.unverifiedNote")}</p>}
    </li>
  );
}
