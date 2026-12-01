import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { useInvites, useIssueInvite, useRevokeInvite } from "@/api/staff";
import type { Application, InviteIssued } from "@/api/types";
import { useCan } from "@/app/StaffLayout";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { errorText } from "@/lib/errors";
import { formatDate } from "@/lib/format";

const CAN_INVITE = new Set(["applied", "invited", "screening_in_progress", "pending_review"]);

export function InvitesPanel({ app }: { app: Application }) {
  const { t } = useTranslation();
  const can = useCan();
  const invites = useInvites(app.id);
  const issue = useIssueInvite(app.id);
  const revoke = useRevokeInvite(app.id);
  const [issued, setIssued] = useState<InviteIssued | null>(null);
  const live = (invites.data ?? []).filter((i) => !i.revoked_at && !i.consumed_at && new Date(i.expires_at) > new Date());
  const link = issued ? `${window.location.origin}${issued.link}` : "";

  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-col items-start gap-2.5">
        <h2 className="text-sm font-medium">{t("application.invites.title")}</h2>
        {can.write && CAN_INVITE.has(app.stage) && (
          <Button
            size="sm"
            variant={live.length || app.stage !== "applied" ? "secondary" : "primary"}
            pending={issue.isPending}
            onClick={() =>
              issue.mutate(undefined, {
                onSuccess: (res) => setIssued(res),
                onError: (err) => toast.error(errorText(t, err)),
              })
            }
          >
            {live.length || (invites.data ?? []).length > 0 ? t("application.invites.reissue") : t("application.invites.issue")}
          </Button>
        )}
      </div>
      {invites.data && invites.data.length === 0 && <p className="text-sm text-ink-faint">{t("application.invites.none")}</p>}
      <ul className="flex flex-col gap-1.5">
        {(invites.data ?? []).slice(0, 4).map((inv) => (
          <li key={inv.id} className="flex items-center justify-between gap-3 text-sm">
            <span className="text-ink-soft tabular">
              {inv.revoked_at
                ? t("application.invites.revokedAt", { date: formatDate(inv.revoked_at, true) })
                : inv.consumed_at
                  ? t("application.invites.consumedAt", { date: formatDate(inv.consumed_at, true) })
                  : t("application.invites.expires", { date: formatDate(inv.expires_at, true) })}
            </span>
            {can.write && !inv.revoked_at && !inv.consumed_at && (
              <Button
                size="sm"
                variant="link"
                onClick={() =>
                  revoke.mutate(inv.id, {
                    onSuccess: () => toast(t("application.invites.revoked")),
                    onError: (err) => toast.error(errorText(t, err)),
                  })
                }
              >
                {t("application.invites.revoke")}
              </Button>
            )}
          </li>
        ))}
      </ul>

      <Dialog open={!!issued} onOpenChange={(o) => !o && setIssued(null)}>
        <DialogContent
          title={t("application.invites.onceTitle")}
          description={issued?.emailed_to ? t("application.invites.emailed", { email: issued.emailed_to }) : t("application.invites.once")}
          closeLabel={t("common.close")}
        >
          <div className="flex items-center gap-2 rounded-field border border-line bg-sunken p-1.5 pl-3">
            <code className="min-w-0 flex-1 truncate text-sm">{link}</code>
            <Button size="sm" variant="primary" onClick={() => void navigator.clipboard.writeText(link).then(() => toast(t("common.copied")))}>
              {t("common.copy")}
            </Button>
          </div>
          {issued && <p className="mt-3 text-sm text-ink-soft">{t("application.invites.expires", { date: formatDate(issued.invite.expires_at, true) })}</p>}
        </DialogContent>
      </Dialog>
    </section>
  );
}
