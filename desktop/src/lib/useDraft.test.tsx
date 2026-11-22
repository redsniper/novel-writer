import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { useDraft } from "./useDraft";

interface Draft {
  title: string;
  tags: string[];
}

describe("useDraft", () => {
  it("tracks edits and does not clobber dirty drafts on server updates", () => {
    const first: Draft = { title: "旧题", tags: ["一"] };
    const { result, rerender } = renderHook(({ source }) => useDraft(source), {
      initialProps: { source: first },
    });

    act(() => {
      result.current.update({ ...result.current.draft, title: "新题" });
    });
    expect(result.current.dirty).toBe(true);
    expect(result.current.draft.title).toBe("新题");

    rerender({ source: { title: "服务端更新", tags: ["二"] } });
    expect(result.current.draft.title).toBe("新题");

    act(() => result.current.markClean());
    rerender({ source: { title: "服务端更新", tags: ["二"] } });
    expect(result.current.draft.title).toBe("服务端更新");
    expect(result.current.dirty).toBe(false);
  });

  it("resets to the latest source", () => {
    const { result, rerender } = renderHook(({ source }) => useDraft(source), {
      initialProps: { source: { title: "A", tags: [] as string[] } },
    });
    act(() => result.current.update({ title: "B", tags: [] }));
    rerender({ source: { title: "C", tags: [] } });
    act(() => result.current.reset());
    expect(result.current.draft.title).toBe("C");
    expect(result.current.dirty).toBe(false);
  });
});
