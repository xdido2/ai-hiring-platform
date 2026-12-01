import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { useAbortSession, useGradeSession, useSessions } from "@/api/staff";
import type { Session } from "@/api/types";
import { useCan } from "@/app/StaffLayout";
import { sessionTone } from "@/components/tones";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Field, Textarea } from "@/components/ui/field";
import { Pill } from "@/components/ui/pill";
import { errorText } from "@/lib/errors";
import { formatDate, formatMs } from "@/lib/format";

const LIVE = new Set(["pending", "active", "disconnected"]);

export function SessionsPanel({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const sessions = useSessions(appId);
  const list = sessions.data ?? [];
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-sm font-medium">{t("application.sessions.title")}</h2>
      {list.length === 0 && <p className="text-sm text-ink-faint">{t("application.sessions.none")}</p>}
      <ul className="flex flex-col gap-3">
        {list.slice(0, 3).map((s) => (
          <SessionRow key={s.id} appId={appId} s={s} />
        ))}
      </ul>
    </section>
  );
}

function SessionRow({ appId, s }: { appId: string; s: Session }) {
  const { t } = useTranslation();
  const can = useCan();
  const grade = useGradeSession(appId);
  const live = LIVE.has(s.status);
  return (
    <li className="flex flex-col gap-1.5 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Pill tone={sessionTone[s.status]} dot={s.status === "active"}>
          {s.status === "active" ? t("application.sessions.live") : t(`enums.sessionStatus.${s.status}`)}
        </Pill>
        <span className="text-ink-soft">{t(`enums.mode.${s.effective_mode}`)}</span>
        {s.started_at && <span className="text-ink-faint tabular">{formatDate(s.started_at, true)}</span>}
      </div>
      <p className="text-ink-soft tabular">
        {[
          s.end_reason ? t(`enums.endReason.${s.end_reason}`) : null,
          s.elapsed_sec ? formatMs(s.elapsed_sec * 1000) : null,
          t("application.sessions.turns", { count: s.turn_count }),
          s.reconnect_count ? t("application.sessions.reconnects", { count: s.reconnect_count }) : null,
          s.mode !== s.effective_mode ? t("application.sessions.modeChanged") : null,
        ]
          .filter(Boolean)
          .join(", ")}
      </p>
      {can.write && (
        <div className="flex gap-2">
          {live && <AbortButton appId={appId} sessionId={s.id} />}
          {(s.status === "abandoned" || s.status === "completed") && (
            <Button
              size="sm"
              variant="link"
              pending={grade.isPending}
              onClick={() =>
                grade.mutate(s.id, {
                  onSuccess: () => toast(t("application.sessions.gradeQueued")),
                  onError: (err) => toast.error(errorText(t, err)),
                })
              }
            >
              {t("application.sessions.grade")}
            </Button>
          )}
        </div>
      )}
    </li>
  );
}

function AbortButton({ appId, sessionId }: { appId: string; sessionId: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const abort = useAbortSession(appId);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <Button size="sm" variant="danger" onClick={() => setOpen(true)}>
        {t("application.sessions.abort")}
      </Button>
      <DialogContent
        title={t("application.sessions.abortTitle")}
        description={t("application.sessions.abortLead")}
        closeLabel={t("common.close")}
        footer={
          <Button
            variant="danger"
            pending={abort.isPending}
            disabled={reason.trim().length < 3}
            onClick={() =>
              abort.mutate(
                { sessionId, reason: reason.trim() },
                {
                  onSuccess: () => {
                    toast(t("application.sessions.aborted"));
                    setOpen(false);
                  },
                  onError: (err) => toast.error(errorText(t, err)),
                },
              )
            }
          >
            {t("application.sessions.abort")}
          </Button>
        }
      >
        <Field label={t("application.sessions.abortReason")}>
          {(id) => <Textarea id={id} rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />}
        </Field>
      </DialogContent>
    </Dialog>
  );
}
