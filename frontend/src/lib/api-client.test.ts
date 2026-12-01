import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, request } from "./api-client";

function reply(status: number, body: unknown, headers: Record<string, string> = {}) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...headers } })));
}

describe("api client errors", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("keeps AppError code and message", async () => {
    reply(409, { error: { code: "conflict", message: "weights of scored criteria sum to 0.9, must be exactly 1" } });
    await expect(request("/x", { audience: "none" })).rejects.toMatchObject({ status: 409, code: "conflict", message: expect.stringContaining("0.9") });
  });

  it("flattens FastAPI validation detail into fields", async () => {
    reply(422, { detail: [{ loc: ["body", "reason"], msg: "String should have at least 3 characters" }] });
    const err = (await request("/x", { audience: "none" }).catch((e) => e)) as ApiError;
    expect(err.code).toBe("validation");
    expect(err.fields).toEqual({ reason: "String should have at least 3 characters" });
  });

  it("reads Retry-After on 503", async () => {
    reply(503, { error: { code: "capacity", message: "busy" } }, { "retry-after": "60" });
    await expect(request("/x", { audience: "none" })).rejects.toMatchObject({ code: "capacity", retryAfter: 60 });
  });

  it("turns a network failure into code network", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    await expect(request("/x", { audience: "none" })).rejects.toMatchObject({ status: 0, code: "network" });
  });
});
