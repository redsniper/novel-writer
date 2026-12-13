import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { UsageReport } from "../lib/types";
import { TokenUsageDialog } from "./TokenUsageDialog";

const REPORT: UsageReport = {
  summary: {
    session_id: "s-20260101-000000-abcdef",
    calls: 3,
    input_tokens: 9000,
    output_tokens: 1500,
    cache_hit_tokens: 6000,
    cache_miss_tokens: 3000,
    total_tokens: 10500,
    cache_hit_rate: 6000 / 9000,
    duration_ms: 42100,
    estimated_calls: 1,
    model: "deepseek-v4-pro",
    updated_at: "2026-01-01T12:34:00Z",
    by_stage: [
      {
        stage: "overview",
        calls: 2,
        input_tokens: 6000,
        output_tokens: 800,
        cache_hit_tokens: 4500,
        cache_miss_tokens: 1500,
        total_tokens: 6800,
        cache_hit_rate: 0.75,
        duration_ms: 30000,
        estimated_calls: 0,
      },
      {
        stage: "chapters",
        calls: 1,
        input_tokens: 3000,
        output_tokens: 700,
        cache_hit_tokens: 1500,
        cache_miss_tokens: 1500,
        total_tokens: 3700,
        cache_hit_rate: 0.5,
        duration_ms: 12100,
        estimated_calls: 1,
      },
    ],
  },
  calls: [
    {
      id: "usage-2",
      session_id: "s-20260101-000000-abcdef",
      job_id: "job-2",
      stage: "chapters",
      purpose: "第1章正文",
      model: "deepseek-v4-pro",
      input_tokens: 3000,
      output_tokens: 700,
      cache_hit_tokens: 1500,
      cache_miss_tokens: 1500,
      total_tokens: 3700,
      cache_hit_rate: 0.5,
      duration_ms: 12100,
      estimated: true,
      created_at: "2026-01-01T12:34:00Z",
    },
  ],
};

afterEach(cleanup);

describe("TokenUsageDialog", () => {
  it("shows the accumulated book ledger, stage split and recent calls", () => {
    render(
      <TokenUsageDialog
        open
        report={REPORT}
        demo={false}
        activeJob={null}
        onClose={vi.fn()}
      />,
    );

    expect(
      screen.getByRole("heading", { name: "本书用量" }),
    ).toBeInTheDocument();
    expect(screen.getByText("10,500")).toBeInTheDocument();
    expect(screen.getByText("66.7%")).toBeInTheDocument();
    expect(screen.getByText(/3 次模型调用/)).toBeInTheDocument();
    expect(screen.getByText("按阶段")).toBeInTheDocument();
    expect(screen.getByText("梗概")).toBeInTheDocument();
    expect(screen.getByText("正文")).toBeInTheDocument();
    expect(screen.getByText("第1章正文")).toBeInTheDocument();
    expect(screen.getByText("估算")).toBeInTheDocument();
    expect(screen.getByText(/缓存命中率 =/)).toBeInTheDocument();
  });

  it("explains the empty ledger before the first model call", () => {
    render(
      <TokenUsageDialog
        open
        report={null}
        demo
        activeJob={null}
        onClose={vi.fn()}
      />,
    );

    expect(screen.getByText("还没有用量记录")).toBeInTheDocument();
    expect(screen.getByText(/每次模型返回后/)).toBeInTheDocument();
    expect(screen.getAllByText(/演示模式/).length).toBeGreaterThan(0);
    expect(screen.getByText("0")).toBeInTheDocument();
  });
});
