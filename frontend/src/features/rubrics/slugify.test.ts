import { describe, expect, it } from "vitest";
import { decisionFor } from "@/features/scorecard/DecisionPanel";
import { slugify } from "./RubricTab";

describe("criterion code from title", () => {
  it("transliterates Russian and Uzbek Cyrillic", () => {
    expect(slugify("Опыт с PostgreSQL", "x")).toBe("opyt_s_postgresql");
    expect(slugify("Қўшимча тажриба", "x")).toBe("qoshimcha_tazhriba");
  });
  it("drops the Uzbek okina and falls back when nothing usable is left", () => {
    expect(slugify("Oʻzbek tili", "x")).toBe("ozbek_tili");
    expect(slugify("123", "criterion_1")).toBe("criterion_1");
  });
});

describe("decision naming", () => {
  it("names agreement and disagreement with the AI recommendation", () => {
    expect(decisionFor("shortlisted", "advance")).toBe("approve_ai");
    expect(decisionFor("rejected", "advance")).toBe("override_reject");
    expect(decisionFor("shortlisted", "reject")).toBe("override_advance");
    expect(decisionFor("rejected", "borderline")).toBe("reject");
    expect(decisionFor("shortlisted", null)).toBe("shortlist");
  });
});
