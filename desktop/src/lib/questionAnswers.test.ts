import { describe, expect, it } from "vitest";
import type { Question } from "./types";
import {
  buildAnswerMessage,
  isQuestionAnswered,
  questionProgress,
  setCustomAnswer,
  toggleQuestionOption,
  type QuestionAnswers,
} from "./questionAnswers";

function question(overrides: Partial<Question>): Question {
  return {
    id: "",
    header: "需求",
    question: "请选择？",
    options: [],
    multiple: false,
    context: "",
    ...overrides,
  };
}

const single = question({
  header: "叙述视角",
  options: [
    { label: "第一人称", description: "" },
    { label: "第三人称限知", description: "" },
  ],
});
const multiple = question({
  header: "目标读者",
  multiple: true,
  options: [
    { label: "男频网文读者", description: "" },
    { label: "成人向读者", description: "" },
  ],
});

describe("question answers", () => {
  it("replaces a single choice and toggles a multi choice", () => {
    let answer = toggleQuestionOption(single, undefined, "第一人称");
    expect(answer.selected).toEqual(["第一人称"]);

    answer = toggleQuestionOption(single, answer, "第三人称限知");
    expect(answer.selected).toEqual(["第三人称限知"]);

    let multi = toggleQuestionOption(multiple, undefined, "男频网文读者");
    multi = toggleQuestionOption(multiple, multi, "成人向读者");
    expect(multi.selected).toEqual(["男频网文读者", "成人向读者"]);
    multi = toggleQuestionOption(multiple, multi, "成人向读者");
    expect(multi.selected).toEqual(["男频网文读者"]);
  });

  it("counts selections and custom text as answers", () => {
    const answers: QuestionAnswers = {
      0: { selected: ["第三人称限知"], custom: "" },
      1: { selected: [], custom: "  " },
    };
    expect(isQuestionAnswered(answers[0])).toBe(true);
    expect(isQuestionAnswered(answers[1])).toBe(false);
    expect(questionProgress([single, multiple], answers)).toEqual({
      total: 2,
      answered: 1,
      missing: 1,
      complete: false,
    });

    answers[1] = setCustomAnswer(answers[1], "以成年读者为主");
    expect(questionProgress([single, multiple], answers).complete).toBe(true);
  });

  it("builds one message containing every confirmed answer", () => {
    const answers: QuestionAnswers = {
      0: { selected: ["第三人称限知"], custom: "" },
      1: { selected: ["男频网文读者", "成人向读者"], custom: "不要爽文套路" },
    };
    expect(buildAnswerMessage([single, multiple], answers)).toBe(
      "我确认以下回答，请一并更新需求：\n" +
        "关于「叙述视角」：第三人称限知\n" +
        "关于「目标读者」：男频网文读者、成人向读者；补充：不要爽文套路",
    );
  });

  it("uses the question text when the header is missing or generic", () => {
    const unlabeled = question({ header: "", question: "你希望故事停在哪里？" });
    expect(
      buildAnswerMessage([unlabeled], { 0: { selected: [], custom: "都可以" } }),
    ).toContain("关于「你希望故事停在哪里？」：都可以");

    const generic = question({ header: "需求", question: "结局要更冷还是更暖？" });
    expect(
      buildAnswerMessage([generic], { 0: { selected: ["更冷"], custom: "" } }),
    ).toContain("关于「结局要更冷还是更暖？」：更冷");
  });
});
