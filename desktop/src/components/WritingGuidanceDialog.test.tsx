import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../lib/api";
import type { ProjectState, WritingGuidance } from "../lib/types";
import { WritingGuidanceDialog } from "./WritingGuidanceDialog";

vi.mock("../lib/api", () => ({
  api: {
    getGuidance: vi.fn(),
    saveGuidance: vi.fn(),
  },
}));

const EMPTY_GUIDANCE: WritingGuidance = {
  negative: { words: [], phrases: [], styles: [], notes: "" },
  reference_samples: [],
  updated_at: "",
  revision: 0,
};

const SESSION = {
  id: "s-20260101-000000-abcdef",
  title: "雾港来信",
} as ProjectState;

const onClose = vi.fn();
const onSaved = vi.fn();
const notify = vi.fn();

function renderDialog() {
  render(
    <WritingGuidanceDialog
      open
      session={SESSION}
      blocked={false}
      onClose={onClose}
      onSaved={onSaved}
      notify={notify}
    />,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.getGuidance).mockResolvedValue(EMPTY_GUIDANCE);
  vi.mocked(api.saveGuidance).mockImplementation(async (_sid, guidance) => ({
    state: {
      ...SESSION,
      negative_count: guidance.negative.words.length,
      reference_sample_count: guidance.reference_samples.length,
    } as ProjectState,
    guidance: {
      ...guidance,
      updated_at: "2026-01-01T00:00:00Z",
      revision: 1,
      reference_samples: guidance.reference_samples.map((sample, index) => ({
        ...sample,
        id: `ref-00${index + 1}`,
      })),
    },
  }));
});

afterEach(cleanup);

describe("WritingGuidanceDialog", () => {
  it("is optional and does not save when nothing is configured", async () => {
    renderDialog();
    await screen.findByText(/两项都可留空/);
    expect(screen.getByRole("button", { name: /保存约束/ })).toBeDisabled();
    expect(api.saveGuidance).not.toHaveBeenCalled();
  });

  it("adds a negative word and a scene sample, then saves both", async () => {
    renderDialog();
    await screen.findByRole("heading", { name: "负向清单" });

    fireEvent.change(
      screen.getByPlaceholderText("例如：不禁、仿佛、深深地"),
      { target: { value: "不禁" } },
    );
    fireEvent.click(screen.getAllByRole("button", { name: "添加" })[0]);
    expect(screen.getByText("不禁")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /添加参考样本/ }));
    fireEvent.change(screen.getByPlaceholderText(/适用场景/), {
      target: { value: "雨夜对峙" },
    });
    fireEvent.change(screen.getByPlaceholderText(/粘贴一段/), {
      target: { value: "雨从站台边缘斜进来，他把伞收了一半，没有看她。" },
    });
    fireEvent.change(screen.getByPlaceholderText(/希望借鉴什么/), {
      target: { value: "只写动作，不解释心理" },
    });

    fireEvent.click(screen.getByRole("button", { name: /保存约束/ }));
    await waitFor(() => expect(api.saveGuidance).toHaveBeenCalledTimes(1));

    const [sessionId, payload] = vi.mocked(api.saveGuidance).mock.calls[0];
    expect(sessionId).toBe(SESSION.id);
    expect(payload.negative.words).toEqual(["不禁"]);
    expect(payload.reference_samples).toHaveLength(1);
    expect(payload.reference_samples[0].scenario).toBe("雨夜对峙");
    expect(payload.reference_samples[0].notes).toBe("只写动作，不解释心理");
    expect(onSaved).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
