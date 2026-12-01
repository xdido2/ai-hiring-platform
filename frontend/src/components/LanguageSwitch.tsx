import { useTranslation } from "react-i18next";
import { chooseLanguage, LANGS, type Lang } from "@/lib/i18n";
import { cn } from "@/lib/cn";

const SHORT: Record<Lang, string> = { uz: "Oʻz", ru: "Рус", en: "Eng" };

/** Three short options side by side: one tap, no menu to discover. */
export function LanguageSwitch({ className, tone = "default" }: { className?: string; tone?: "default" | "dark" }) {
  const { t, i18n } = useTranslation();
  return (
    <div role="group" aria-label={t("common.language")} className={cn("flex items-center rounded-full p-0.5", tone === "dark" ? "bg-white/10" : "bg-sunken", className)}>
      {LANGS.map((lng) => {
        const active = i18n.language === lng;
        return (
          <button
            key={lng}
            type="button"
            lang={lng}
            aria-pressed={active}
            title={t(`lang.${lng}`)}
            onClick={() => chooseLanguage(lng)}
            className={cn(
              "rounded-full px-2.5 py-1 text-sm transition-colors",
              tone === "dark"
                ? active
                  ? "bg-white/90 text-ink"
                  : "text-white/75 hover:text-white"
                : active
                  ? "bg-surface text-ink"
                  : "text-ink-soft hover:text-ink",
            )}
          >
            {SHORT[lng]}
          </button>
        );
      })}
    </div>
  );
}
