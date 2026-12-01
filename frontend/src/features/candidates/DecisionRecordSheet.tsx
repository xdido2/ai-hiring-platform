import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ScrollText } from "lucide-react";
import { useDecisionRecord } from "@/api/staff";
import { ErrorPanel, LoadingRows } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Dialog, SheetContent } from "@/components/ui/dialog";

/** FR-F-06: everything a decision rested on, as one record. Shown raw on purpose: it is the evidence trail. */
export function DecisionRecordSheet({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const record = useDecisionRecord(appId, open);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <Button variant="quiet" size="sm" onClick={() => setOpen(true)}>
        <ScrollText />
        {t("application.decisionRecord")}
      </Button>
      <SheetContent title={t("application.decisionRecord")} closeLabel={t("common.close")} className="w-[min(94vw,40rem)]">
        {record.isPending ? (
          <LoadingRows />
        ) : record.isError ? (
          <ErrorPanel error={record.error} />
        ) : (
          <pre className="whitespace-pre-wrap break-words rounded-field bg-sunken p-4 text-[0.8rem] leading-relaxed text-ink-soft">
            {JSON.stringify(record.data, null, 2)}
          </pre>
        )}
      </SheetContent>
    </Dialog>
  );
}
