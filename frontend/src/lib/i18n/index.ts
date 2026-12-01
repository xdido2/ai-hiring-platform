import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import { readJSON, writeJSON } from "../storage";
import { en } from "./en";
import { ru } from "./ru";
import { uz } from "./uz";

export type Lang = "ru" | "uz" | "en";
export const LANGS: Lang[] = ["uz", "ru", "en"];

const KEY = "hiring.lang";

export function isLang(v: unknown): v is Lang {
  return v === "ru" || v === "uz" || v === "en";
}

const chosen = readJSON<Lang>("local", KEY);

void i18n.use(initReactI18next).init({
  resources: { ru: { translation: ru }, en: { translation: en }, uz: { translation: uz } },
  lng: isLang(chosen) ? chosen : "ru",
  fallbackLng: "ru",
  interpolation: { escapeValue: false },
  returnNull: false,
});

document.documentElement.lang = i18n.language;
i18n.on("languageChanged", (lng) => {
  document.documentElement.lang = lng;
});

/** The person picked a language: remember it and stop applying defaults. */
export function chooseLanguage(lng: Lang) {
  writeJSON("local", KEY, lng);
  void i18n.changeLanguage(lng);
}

/** The language the person explicitly picked, if any. */
export function chosenLanguage(): Lang | null {
  const saved = readJSON<Lang>("local", KEY);
  return isLang(saved) ? saved : null;
}

/** A sensible default (the staff member's locale, the job's language), unless the person already chose. */
export function suggestLanguage(lng: string | null | undefined) {
  if (readJSON<Lang>("local", KEY) || !isLang(lng)) return;
  if (i18n.language !== lng) void i18n.changeLanguage(lng);
}

export default i18n;
