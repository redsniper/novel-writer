import { describe, expect, it } from "vitest";
import { countWords, formatBytes, splitTags, stageIndex, toLines } from "./format";

describe("format helpers", () => {
  it("counts Chinese characters and Latin words", () => {
    expect(countWords("雾从堤岸爬上来。")).toBe(7);
    expect(countWords("The fog rose, 林晚 waited.")).toBe(6);
    expect(countWords("", "zh-CN")).toBe(0);
  });

  it("splits Chinese and English tag separators", () => {
    expect(splitTags("悬疑，成长, 记忆、归乡")).toEqual(["悬疑", "成长", "记忆", "归乡"]);
    expect(splitTags("  ")).toEqual([]);
  });

  it("normalizes multiline beats", () => {
    expect(toLines(" 第一拍 \n\n第二拍\n ")).toEqual(["第一拍", "第二拍"]);
  });

  it("formats bytes", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(2048)).toContain("KB");
  });

  it("maps stages to stable indices", () => {
    expect(stageIndex("ideas")).toBe(0);
    expect(stageIndex("publish")).toBe(6);
  });
});
