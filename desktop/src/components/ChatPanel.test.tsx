import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ChatPanel } from "./ChatPanel";
import type { ChatMessage, ProjectState, Question } from "../lib/types";

const SESSION = { id: "session-1" } as unknown as ProjectState;

const PERSPECTIVE: Question = {
  id: "q-1",
  header: "叙述视角",
  question: "全书用哪种叙述视角？",
  options: [
    { label: "第一人称·男主我", description: "代入感最强" },
    { label: "第三人称限知", description: "跟随男主" },
  ],
  multiple: false,
  context: "",
};

const AUDIENCE: Question = {
  id: "q-2",
  header: "目标读者",
  question: "这本书主要写给哪类读者看？",
  options: [
    { label: "男频网文读者", description: "" },
    { label: "成人向读者", description: "" },
  ],
  multiple: false,
  context: "",
};

const ENDING: Question = {
  id: "q-3",
  header: "结局温度",
  question: "你希望结局更偏向哪一种？",
  options: [],
  multiple: false,
  context: "",
};

function assistantMessage(id: string, questions: Question[]): ChatMessage {
  return {
    id,
    role: "assistant",
    content: "还差最后两项，选完即可定稿。",
    created_at: new Date().toISOString(),
    questions,
    job_id: "job-1",
    kind: "intake",
  };
}

function renderPanel(
  messages: ChatMessage[],
  onSend: (text: string) => Promise<boolean>,
) {
  render(
    <ChatPanel
      session={SESSION}
      messages={messages}
      activeJob={null}
      streamText=""
      stage="ideas"
      busy={false}
      onSend={onSend}
      onCancel={() => {}}
      onClose={() => {}}
    />,
  );
}

afterEach(cleanup);

describe("ChatPanel question batches", () => {
  it("waits for every answer and submits the batch only on confirmation", async () => {
    const onSend = vi.fn(async (_text: string) => true);
    renderPanel([assistantMessage("msg-1", [PERSPECTIVE, AUDIENCE])], onSend);

    const confirm = screen.getByRole("button", { name: /确认全部/ });
    expect(confirm).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: /第三人称限知/ }));
    expect(onSend).not.toHaveBeenCalled();
    expect(confirm).toBeDisabled();
    expect(screen.getByText("已选 1 / 2 题")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /男频网文读者/ }));
    expect(onSend).not.toHaveBeenCalled();
    expect(confirm).toBeEnabled();
    expect(screen.getByText("已选 2 / 2 题")).toBeInTheDocument();

    fireEvent.click(confirm);
    await waitFor(() => expect(onSend).toHaveBeenCalledTimes(1));

    const message = onSend.mock.calls[0][0];
    expect(message).toContain("关于「叙述视角」：第三人称限知");
    expect(message).toContain("关于「目标读者」：男频网文读者");
    expect(message.startsWith("我确认以下回答")).toBe(true);
    await waitFor(() =>
      expect(screen.getByText("已确认全部回答，一并交给编辑。")).toBeInTheDocument(),
    );
  });

  it("accepts a written answer for an open-ended question", async () => {
    const onSend = vi.fn(async (_text: string) => true);
    renderPanel([assistantMessage("msg-2", [ENDING])], onSend);

    const confirm = screen.getByRole("button", { name: /确认全部/ });
    expect(confirm).toBeDisabled();

    fireEvent.change(screen.getByLabelText("回答「结局温度」"), {
      target: { value: "冷一点，但留一线希望" },
    });
    expect(confirm).toBeEnabled();

    fireEvent.click(confirm);
    await waitFor(() => expect(onSend).toHaveBeenCalledTimes(1));
    expect(onSend.mock.calls[0][0]).toContain(
      "关于「结局温度」：冷一点，但留一线希望",
    );
  });

  it("keeps every selection when handing the batch back fails", async () => {
    const onSend = vi.fn(async (_text: string) => false);
    renderPanel([assistantMessage("msg-3", [PERSPECTIVE, AUDIENCE])], onSend);

    fireEvent.click(screen.getByRole("button", { name: /第三人称限知/ }));
    fireEvent.click(screen.getByRole("button", { name: /成人向读者/ }));
    const confirm = screen.getByRole("button", { name: /确认全部/ });
    fireEvent.click(confirm);

    await waitFor(() => expect(onSend).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(confirm).toBeEnabled());
    expect(confirm).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /第三人称限知/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("button", { name: /成人向读者/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.queryByText("已确认全部回答，一并交给编辑。")).not.toBeInTheDocument();
  });

  it("keeps earlier question cards read-only so they cannot hand back twice", () => {
    const onSend = vi.fn(async (_text: string) => true);
    renderPanel(
      [
        assistantMessage("msg-old", [PERSPECTIVE]),
        assistantMessage("msg-new", [AUDIENCE]),
      ],
      onSend,
    );

    const oldOption = screen.getByRole("button", { name: /第三人称限知/ });
    expect(oldOption).toBeDisabled();
    fireEvent.click(oldOption);
    expect(onSend).not.toHaveBeenCalled();

    const newOption = screen.getByRole("button", { name: /成人向读者/ });
    expect(newOption).toBeEnabled();
    fireEvent.click(newOption);
    expect(newOption).toHaveAttribute("aria-pressed", "true");
    expect(onSend).not.toHaveBeenCalled();
  });
});
