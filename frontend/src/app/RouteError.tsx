import { useTranslation } from "react-i18next";
import { isRouteErrorResponse, Link, useRouteError } from "react-router";
import { errorText } from "@/lib/errors";

export function RouteError() {
  const { t } = useTranslation();
  const error = useRouteError();
  const missing = !error || (isRouteErrorResponse(error) && error.status === 404);
  return (
    <main className="mx-auto max-w-xl px-6 py-24">
      <h1 className="font-serif text-3xl font-medium">{t("errors.pageTitle")}</h1>
      <p className="mt-3 text-ink-soft">{missing ? t("errors.pageMissing") : errorText(t, error)}</p>
      <Link to="/jobs" className="mt-8 inline-block text-rose-deep underline-offset-4 hover:underline">
        {t("errors.toJobs")}
      </Link>
    </main>
  );
}
