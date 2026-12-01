import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { LanguageSwitch } from "@/components/LanguageSwitch";
import { cn } from "@/lib/cn";

/** The candidate's frame: quiet, one column, the language one tap away. */
export function CandidateShell({ children, wide }: { children: ReactNode; wide?: boolean }) {
  const { t } = useTranslation();
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex items-center justify-between px-5 py-5 sm:px-10">
        <span className="font-serif text-xl font-medium">{t("common.appName")}</span>
        <LanguageSwitch />
      </header>
      <main className={cn("mx-auto w-full flex-1 px-5 pb-16 pt-6 sm:px-10", wide ? "max-w-6xl" : "max-w-xl")}>{children}</main>
      <footer className="px-5 pb-6 text-center text-sm text-ink-faint sm:px-10">{t("candidate.poweredBy")}</footer>
    </div>
  );
}
