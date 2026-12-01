import { describe, expect, it } from "vitest";
import { isStaleBuildError } from "./stale-build";

describe("isStaleBuildError", () => {
  it("recognises a missing chunk after a redeploy, in each browser's words", () => {
    expect(isStaleBuildError(new TypeError("Importing a module script failed."))).toBe(true);
    expect(isStaleBuildError(new TypeError("Failed to fetch dynamically imported module: /assets/JobLayout-abc.js"))).toBe(true);
    expect(isStaleBuildError(new TypeError("error loading dynamically imported module"))).toBe(true);
  });

  it("leaves every other error alone", () => {
    expect(isStaleBuildError(new Error("Request failed with status 500"))).toBe(false);
    expect(isStaleBuildError(null)).toBe(false);
  });
});
