import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { useDecide } from "@/api/staff";
import type { ApplicationStage, ReviewDecision, Scorecard } from "@/api/types";
import { useCan } from "@/app/StaffLayout";
import { Button } from "@/components/ui/button";
import { Field, Textarea } from "@/components/ui/field";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { formatDate } from "@/lib/format";

type Outcome = "shortlisted" | "rejected";

// Which outcomes a human may record from each stage (domain/lifecycle.py, actor "decision").
const ALLOWED: Record<ApplicationStage, Outcome[]> = {
  applied: ["rejected"],
  invited: ["rejected"],
  screening_in_progress: [],
  pending_review: ["shortlisted", "rejected"],
  shortlisted: ["rejected"],
  rejected: ["shortlisted"],
};

/**
 * The person picks an outcome; the panel names how it relates to the AI's
 * recommendation (agree / against) so the record says what really happened.
 */
export function decisionFor(outcome: Outcome, recommendation: string | null | undefined): ReviewDecision {
  if (recommendation === "advance") return outcome === "shortlisted" ? "approve_ai" : "override_reject";
  if (recommendation === "reject") return outcome === "rejected" ? "approve_ai" : "override_advance";
  return outcome === "shortlisted" ? "shortlist" : "reject";
}

export function DecisionPanel({ data }: { data: Scorecard }) {
  const { t } = useTranslation();
  const can = useCan();
  const decide = useDecide(data.application_id);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [reason, setReason] = useState("");
  const allowed = ALLOWED[data.stage];
  const run = data.run && ["succeeded", "awaiting_review"].includes(data.run.status) ? data.run : null;
  const contested = run?.status === "awaiting_review" || run?.criteria.some((c) => c.needs_review);
  const decision = outcome ? decisionFor(outcome, run?.recommendation) : null;

  function submit() {
    if (!decision) return;
    decide.mutate(
      { decision, reason: reason.trim(), grading_run_id: run?.run_id ?? null },
      {
        onSuccess: (row) => {
          toast(t("decision.done", { stage: t(`enums.stage.${row.new_stage}`) }));
          setOutcome(null);
          setReason("");
        },
        onError: (err) => toast.error(errorText(t, err)),
      },
    );
  }

  return (
    <section aria-labelledby="decision-h" className="flex flex-col gap-5">
      <div>
        <h2 id="decision-h" className="font-serif text-2xl font-medium">
          {t("decision.title")}
        </h2>
        <p className="mt-1 text-ink-soft">{t("decision.lead")}</p>
      </div>

      {can.decide && allowed.length > 0 && (
        <div className="flex flex-col gap-4 rounded-panel border border-line bg-surface p-5">
          {contested && <p className="rounded-field bg-honey-soft px-3 py-2 text-sm text-honey-deep">{t("decision.needsReview")}</p>}
          <div role="radiogroup" aria-label={t("decision.choose")} className="flex flex-wrap gap-2">
            {allowed.map((o) => (
              <button
                key={o}
                role="radio"
                aria-checked={outcome === o}
                onClick={() => setOutcome(o)}
                className={cn(
                  "rounded-full border px-5 py-2.5 transition-colors",
                  outcome === o
                    ? o === "shortlisted"
                      ? "border-olive-deep bg-olive-soft text-olive-deep"
                      : "border-clay-deep bg-clay-soft text-clay-deep"
                    : "border-line-strong hover:bg-sunken",
                )}
              >
                {o === "shortlisted" ? t("enums.decision.shortlist") : t("enums.decision.reject")}
              </button>
            ))}
            {decision && (decision === "approve_ai" || decision.startsWith("override")) && (
              <span className="self-center text-sm text-ink-soft">{t(`enums.decision.${decision}`)}</span>
            )}
          </div>
          <Field label={t("decision.reason")}>
            {(id) => (
              <Textarea id={id} rows={3} placeholder={t("decision.reasonPlaceholder")} value={reason} maxLength={2000} onChange={(e) => setReason(e.target.value)} />
            )}
          </Field>
          <div>
            <Button variant="primary" pending={decide.isPending} disabled={!outcome || reason.trim().length < 3} onClick={submit}>
              {t("decision.submit")}
            </Button>
          </div>
        </div>
      )}

      <div>
        <h3 className="text-sm font-medium">{t("decision.history")}</h3>
        {data.decisions.length === 0 ? (
          <p className="mt-2 text-sm text-ink-faint">{t("decision.none")}</p>
        ) : (
          <ol className="mt-2 flex flex-col gap-2">
            {data.decisions.map((d, i) => (
              <li key={i} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-l-2 border-line-strong pl-3">
                <span className="font-medium">{t(`enums.decision.${d.decision}`)}</span>
                <span className="text-sm text-ink-soft">{t(`enums.stage.${d.new_stage}`)}</span>
                <span className="text-sm text-ink-faint tabular">{formatDate(d.created_at, true)}</span>
                <p className="w-full text-[0.95rem] text-ink-soft">{d.reason}</p>
              </li>
            ))}
          </ol>
        )}
      </div>
    </section>
  );
}
