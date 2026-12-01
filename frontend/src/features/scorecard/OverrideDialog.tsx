import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { useOverride } from "@/api/staff";
import type { CriterionRow, CriterionVerdict } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Field, Textarea } from "@/components/ui/field";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { VerdictMark } from "./marks";

const VERDICTS: CriterionVerdict[] = ["met", "partially_met", "not_met", "not_assessed"];

export function OverrideDialog({ appId, row }: { appId: string; row: CriterionRow }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [verdict, setVerdict] = useState<CriterionVerdict>(row.override?.verdict ?? row.ai_verdict);
  const [reason, setReason] = useState("");
  const override = useOverride(appId);

  function submit() {
    override.mutate(
      { scoreId: row.score_id, verdict, reason: reason.trim() },
      {
        onSuccess: () => {
          toast(t("scorecard.overridden"));
          setOpen(false);
          setReason("");
        },
        onError: (err) => toast.error(errorText(t, err)),
      },
    );
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <Button size="sm" variant="quiet" onClick={() => setOpen(true)}>
        {t("scorecard.override")}
      </Button>
      <DialogContent
        title={t("scorecard.overrideTitle")}
        description={t("scorecard.overrideLead")}
        closeLabel={t("common.close")}
        footer={
          <Button variant="primary" pending={override.isPending} disabled={reason.trim().length < 3 || verdict === row.ai_verdict} onClick={submit}>
            {t("common.save")}
          </Button>
        }
      >
        <div className="flex flex-col gap-5">
          <div className="flex items-center gap-3">
            <span className="text-sm text-ink-soft">{row.title}</span>
            <VerdictMark verdict={row.ai_verdict} prefix={`${t("scorecard.aiVerdict")}:`} />
          </div>
          <div role="radiogroup" className="grid grid-cols-2 gap-2">
            {VERDICTS.map((v) => (
              <button
                key={v}
                role="radio"
                aria-checked={verdict === v}
                onClick={() => setVerdict(v)}
                className={cn(
                  "flex items-center justify-center rounded-field border px-3 py-3 transition-colors",
                  verdict === v ? "border-rose-deep bg-rose-soft" : "border-line-strong hover:bg-sunken",
                )}
              >
                <VerdictMark verdict={v} />
              </button>
            ))}
          </div>
          <Field label={t("scorecard.overrideReason")}>
            {(id) => <Textarea id={id} rows={3} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} />}
          </Field>
        </div>
      </DialogContent>
    </Dialog>
  );
}
