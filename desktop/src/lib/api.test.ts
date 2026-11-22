import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, TOKEN } from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("api client", () => {
  it("adds the launch token and parses a session list", async () => {
    const fetchMock = vi.fn(async (url: string, init: RequestInit) => {
      expect(String(url)).toContain("/api/sessions");
      expect((init.headers as Headers).get("Authorization")).toMatch(/^Bearer/);
      return new Response(JSON.stringify({ sessions: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    await expect(api.listSessions()).resolves.toEqual([]);
    expect(fetchMock).toHaveBeenCalledOnce();
  });

  it("maps structured API errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({ code: "STAGE_LOCKED", message: "请先完成", detail: "前置阶段" }),
          { status: 409, headers: { "Content-Type": "application/json" } },
        ),
      ),
    );
    await expect(api.generateStage("s-x", "overview")).rejects.toMatchObject({
      name: "ApiError",
      status: 409,
      code: "STAGE_LOCKED",
      message: "请先完成",
    } satisfies Partial<ApiError>);
  });

  it("converts network failures into an ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("offline"); }));
    await expect(api.getConfig()).rejects.toMatchObject({ code: "NETWORK" });
  });
});
