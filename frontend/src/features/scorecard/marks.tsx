import { useTranslation } from "react-i18next";
import type { CriterionVerdict, VerificationStatus } from "@/api/types";
import { verdictTone, verificationTone } from "@/components/tones";
import { Pill } from "@/components/ui/pill";
import { percent } from "@/lib/format";

/** Shape as well as colour, so the verdict reads without colour vision. */
function VerdictGlyph({ verdict }: { verdict: CriterionVerdict }) {
  const common = { width: 12, height: 12, viewBox: "0 0 12 12", "aria-hidden": true } as const;
  switch (verdict) {
    case "met":
      return (
        <svg {...common}>
          <circle cx="6" cy="6" r="5" fill="currentColor" />
        </svg>
      );
    case "partially_met":
      return (
        <svg {...common}>
          <circle cx="6" cy="6" r="4.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
          <path d="M6 1.5 A4.5 4.5 0 0 1 6 10.5Z" fill="currentColor" />
        </svg>
      );
    case "not_met":
      return (
        <svg {...common}>
          <circle cx="6" cy="6" r="4.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
        </svg>
      );
    case "not_assessed":
      return (
        <svg {...common}>
          <circle cx="6" cy="6" r="4.5" fill="none" stroke="currentColor" strokeWidth="1.5" strokeDasharray="2 2" />
        </svg>
      );
  }
}

export function VerdictMark({ verdict, prefix }: { verdict: CriterionVerdict; prefix?: string }) {
  const { t } = useTranslation();
  return (
    <Pill tone={verdictTone[verdict]}>
      <VerdictGlyph verdict={verdict} />
      {prefix && <span className="opacity-70">{prefix}</span>}
      {t(`enums.verdict.${verdict}`)}
    </Pill>
  );
}

export function QuoteBadge({ status, score }: { status: VerificationStatus; score: string | null }) {
  const { t } = useTranslation();
  const label = t(`enums.verification.${status}`);
  return (
    <Pill tone={verificationTone[status]} className={status === "unverified" ? "border border-dashed border-clay" : undefined}>
      {label}
      {status === "verified_fuzzy" && score && <span className="tabular opacity-70">{percent(score)}</span>}
    </Pill>
  );
}
