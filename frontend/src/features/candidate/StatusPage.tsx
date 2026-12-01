import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { candidateStatus } from "@/api/candidate";
import type { CandidateStatus } from "@/api/types";
import { Spinner } from "@/components/ui/spinner";
import { candidateToken } from "@/lib/candidate-session";
import type { Dict } from "@/lib/i18n/ru";
import { CandidateShell } from "./CandidateShell";

type Label = keyof Dict["candidate"]["status"]["labels"];

/** Only a neutral stage label: never a score, a verdict or the transcript (Q-09). */
export function StatusPage() {
  const { t } = useTranslation();
  const [status, setStatus] = useState<CandidateStatus | null>(null);
  const [missing, setMissing] = useState(!candidateToken());

  useEffect(() => {
    if (!candidateToken()) return;
    candidateStatus()
      .then(setStatus)
      .catch(() => setMissing(true));
  }, []);

  return (
    <CandidateShell>
      <p className="mt-10 text-sm text-ink-soft">{t("candidate.status.title")}</p>
      {missing ? (
        <h1 className="mt-2 font-serif text-[1.8rem] font-medium leading-tight">{t("candidate.status.missing")}</h1>
      ) : !status ? (
        <p className="mt-6 flex items-center gap-3 text-ink-soft">
          <Spinner />
          {t("common.loading")}
        </p>
      ) : (
        <>
          <h1 className="mt-2 font-serif text-[2rem] font-medium leading-tight">
            {t(`candidate.status.labels.${status.status as Label}`, { defaultValue: status.status })}
          </h1>
          <p className="mt-3 leading-relaxed text-ink-soft">{t("candidate.status.lead")}</p>
        </>
      )}
    </CandidateShell>
  );
}
