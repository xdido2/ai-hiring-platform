import type { TFunction } from "i18next";
import { ApiError } from "./api-client";

/**
 * One place that turns any failure into a sentence for the person.
 * 409/422 messages come from the server and are already specific
 * ("weights sum to 0.9"), so they are shown as written.
 */
export function errorText(t: TFunction, error: unknown): string {
  if (!(error instanceof ApiError)) return t("errors.generic", { message: error instanceof Error ? error.message : String(error) });
  if (error.isNetwork) return t("errors.network");
  switch (error.status) {
    case 401:
      return t("errors.unauthorized");
    case 403:
      return t("errors.forbidden");
    case 404:
      return t("errors.notFound");
    case 413:
      return t("errors.tooLarge");
    case 415:
      return t("errors.unsupported");
    case 429:
      return t("errors.rateLimited", { seconds: error.retryAfter ?? 30 });
    case 503:
      return t("errors.unavailable", { seconds: error.retryAfter ?? 30 });
  }
  if (error.status >= 500) return t("errors.server");
  return error.message;
}
