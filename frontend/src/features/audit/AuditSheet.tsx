import { useState } from "react";
import { useTranslation } from "react-i18next";
import { History } from "lucide-react";
import { useAudit } from "@/api/staff";
import { ErrorPanel, LoadingRows } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Dialog, SheetContent } from "@/components/ui/dialog";
import { formatDate } from "@/lib/format";
import type { Dict } from "@/lib/i18n/ru";

type ActionKey = keyof Dict["audit"]["actions"];

/** Read-only audit trail for one entity (FR-F-04/F-05). */
export function AuditSheet({ entityType, entityId }: { entityType: "application" | "job"; entityId: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const audit = useAudit(entityType, entityId, open);
  const label = (action: string) => {
    const known = t(`audit.actions.${action as ActionKey}`, { defaultValue: "" });
    return known || action;
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <Button variant="quiet" size="sm" onClick={() => setOpen(true)}>
        <History />
        {t("application.audit")}
      </Button>
      <SheetContent title={t("audit.title")} description={t("audit.lead")} closeLabel={t("common.close")}>
        {audit.isPending ? (
          <LoadingRows />
        ) : audit.isError ? (
          <ErrorPanel error={audit.error} onRetry={() => void audit.refetch()} />
        ) : audit.data.length === 0 ? (
          <p className="text-ink-faint">{t("audit.empty")}</p>
        ) : (
          <ol className="flex flex-col">
            {audit.data.map((e) => {
              const payload = e.payload ?? {};
              const reason = typeof payload.reason === "string" ? payload.reason : null;
              const from = typeof payload.from === "string" ? payload.from : null;
              const to = typeof payload.to === "string" ? payload.to : null;
              return (
                <li key={e.id} className="relative border-l border-line-strong pb-5 pl-5 last:pb-0">
                  <span aria-hidden className="absolute -left-[5px] top-1.5 size-2.5 rounded-full bg-rose" />
                  <div className="font-medium">{label(e.action)}</div>
                  <div className="text-sm text-ink-soft tabular">
                    {formatDate(e.created_at, true)}
                    {", "}
                    {e.actor_role ? t(`nav.roles.${e.actor_role as "recruiter"}`, { defaultValue: e.actor_role }) : t("audit.system")}
                  </div>
                  {from && to && (
                    <div className="text-sm text-ink-soft">
                      {t(`enums.stage.${from as "applied"}`, { defaultValue: from })} → {t(`enums.stage.${to as "applied"}`, { defaultValue: to })}
                    </div>
                  )}
                  {reason && <p className="mt-1 text-[0.95rem]">{reason}</p>}
                </li>
              );
            })}
          </ol>
        )}
      </SheetContent>
    </Dialog>
  );
}
