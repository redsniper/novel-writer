import type { Question } from "./types";

/** One question's draft answer, kept locally until the whole batch is confirmed. */
export interface QuestionAnswer {
  selected: string[];
  custom: string;
}

export type QuestionAnswers = Record<number, QuestionAnswer>;

export interface QuestionProgress {
  total: number;
  answered: number;
  missing: number;
  complete: boolean;
}

const EMPTY_ANSWER: QuestionAnswer = { selected: [], custom: "" };

export function answerAt(
  answers: QuestionAnswers | undefined,
  index: number,
): QuestionAnswer {
  return answers?.[index] ?? EMPTY_ANSWER;
}

export function isQuestionAnswered(
  answer: QuestionAnswer | undefined,
): boolean {
  return Boolean(answer && (answer.selected.length > 0 || answer.custom.trim()));
}

/**
 * Select an option without submitting anything. Multi-select questions toggle;
 * single-select questions behave like radios and keep the current choice.
 */
export function toggleQuestionOption(
  question: Question,
  answer: QuestionAnswer | undefined,
  label: string,
): QuestionAnswer {
  const current = answer ?? EMPTY_ANSWER;
  if (!question.multiple) {
    return { ...current, selected: [label] };
  }
  return {
    ...current,
    selected: current.selected.includes(label)
      ? current.selected.filter((item) => item !== label)
      : [...current.selected, label],
  };
}

export function setCustomAnswer(
  answer: QuestionAnswer | undefined,
  custom: string,
): QuestionAnswer {
  return { ...(answer ?? EMPTY_ANSWER), custom };
}

export function questionProgress(
  questions: Question[],
  answers: QuestionAnswers | undefined,
): QuestionProgress {
  const total = questions.length;
  const answered = questions.reduce(
    (count, _question, index) =>
      count + (isQuestionAnswered(answerAt(answers, index)) ? 1 : 0),
    0,
  );
  return {
    total,
    answered,
    missing: Math.max(0, total - answered),
    complete: total > 0 && answered === total,
  };
}

/**
 * One user turn for the whole question batch. Keeping every answer in a single
 * message is what makes the agent process them together instead of once per
 * option click.
 */
export function buildAnswerMessage(
  questions: Question[],
  answers: QuestionAnswers | undefined,
): string {
  const lines = questions.map((question, index) => {
    const answer = answerAt(answers, index);
    const parts: string[] = [];
    if (answer.selected.length > 0) parts.push(answer.selected.join("、"));
    const custom = answer.custom.trim();
    if (custom) parts.push(parts.length > 0 ? `补充：${custom}` : custom);
    const header = question.header.trim();
    const label =
      header && header !== "需求"
        ? header
        : question.question.trim() || `问题 ${index + 1}`;
    return `关于「${label}」：${parts.join("；")}`;
  });
  return `我确认以下回答，请一并更新需求：\n${lines.join("\n")}`;
}
