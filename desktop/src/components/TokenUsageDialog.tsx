import type {
  JobRecord,
  UsageCall,
  UsageReport,
  UsageSummary,
} from "../lib/types";
import { STAGES } from "../lib/types";
import {
  formatClock,
  formatCompactNumber,
  formatDuration,
  formatNumber,
  formatPercent,
} from "../lib/format";
import { Badge, Button, Modal } from "./ui";

const STAGE_LABELS: Record<string, string> = Object.fromEntries(
  STAGES.map((stage) => [stage.key, stage.label]),
);

function stageLabel(stage: string): string {
  if (!stage) return "未分阶段";
  return STAGE_LABELS[stage] || (stage === "other" ? "其他" : stage);
}

function UsageBar({ summary }: { summary: UsageSummary }) {
  const total = Math.max(1, summary.total_tokens);
  const segments = [
    {
      key: "cache",
      label: "缓存命中",
      value: summary.cache_hit_tokens,
      tone: "cache",
    },
    {
      key: "miss",
      label: "缓存未命中",
      value: summary.cache_miss_tokens,
      tone: "miss",
    },
    {
      key: "output",
      label: "模型输出",
      value: summary.output_tokens,
      tone: "output",
    },
  ];

  return (
    <div className="usage-composition">
      <div
        className="usage-bar"
        role="img"
        aria-label={`Token 构成：缓存命中 ${summary.cache_hit_tokens}，缓存未命中 ${summary.cache_miss_tokens}，输出 ${summary.output_tokens}`}
      >
        {segments
          .filter((segment) => segment.value > 0)
          .map((segment) => (
            <span
              key={segment.key}
              className={`usage-bar__seg usage-bar__seg--${segment.tone}`}
              style={{ width: `${(segment.value / total) * 100}%` }}
            />
          ))}
      </div>
      <div className="usage-bar__legend">
        {segments.map((segment) => (
          <span key={segment.key} className={`usage-legend usage-legend--${segment.tone}`}>
            <i />
            {segment.label}
            <em>{formatCompactNumber(segment.value)}</em>
          </span>
        ))}
      </div>
    </div>
  );
}

function StageRow({ row }: { row: UsageSummary["by_stage"][number] }) {
  const rate = Math.max(0, Math.min(1, row.cache_hit_rate || 0));
  return (
    <tr>
      <th scope="row">{stageLabel(row.stage)}</th>
      <td>{row.calls}</td>
      <td>{formatCompactNumber(row.input_tokens)}</td>
      <td>{formatCompactNumber(row.output_tokens)}</td>
      <td>
        <span className="usage-rate">
          <span className="usage-rate__track">
            <span style={{ width: `${rate * 100}%` }} />
          </span>
          <em>{formatPercent(rate, 0)}</em>
        </span>
      </td>
      <td className="usage-table__total">{formatCompactNumber(row.total_tokens)}</td>
    </tr>
  );
}

function CallRow({ call }: { call: UsageCall }) {
  return (
    <li className="usage-call">
      <div className="usage-call__what">
        <strong>{call.purpose || "模型调用"}</strong>
        <span>
          {stageLabel(call.stage)} · {formatClock(call.created_at)}
        </span>
      </div>
      <div className="usage-call__tokens">
        <span>
          <em>入</em>
          {formatCompactNumber(call.input_tokens)}
        </span>
        <span>
          <em>出</em>
          {formatCompactNumber(call.output_tokens)}
        </span>
      </div>
      <div className="usage-call__meta">
        <span>{formatPercent(call.cache_hit_rate, 0)} 缓存</span>
        <em>{formatDuration(call.duration_ms)}</em>
      </div>
      {call.estimated ? <Badge tone="gold">估算</Badge> : null}
    </li>
  );
}

export function TokenUsageDialog({
  open,
  report,
  demo,
  activeJob,
  onClose,
}: {
  open: boolean;
  report: UsageReport | null;
  demo: boolean;
  activeJob: JobRecord | null;
  onClose: () => void;
}) {
  const summary = report?.summary;
  const calls = report?.calls ?? [];
  const hasUsage = Boolean(summary && summary.calls > 0);
  const estimated = Boolean(summary && summary.estimated_calls > 0);

  return (
    <Modal
      open={open}
      title="本书用量"
      eyebrow="TOKEN LEDGER"
      onClose={onClose}
      wide
      footer={
        <>
          <span className="modal-foot-note">
            每次调用同步写入 <code>usage.jsonl</code> 与后端日志；数值仅保存在本机。
          </span>
          <Button variant="secondary" onClick={onClose}>
            关闭
          </Button>
        </>
      }
    >
      <div className="usage-dialog">
        {activeJob && (
          <div className="usage-live">
            <span className="ink-pulse" />
            <span>
              「{activeJob.title}」进行中，用量会随每次模型返回实时累加。
            </span>
          </div>
        )}

        <section className="usage-hero" aria-label="累计用量">
          <div className="usage-hero__main">
            <div className="usage-hero__label">全书累计 Token</div>
            <div className="usage-hero__total">
              {formatNumber(summary?.total_tokens ?? 0)}
            </div>
            <div className="usage-hero__meta">
              {summary?.calls ?? 0} 次模型调用
              {hasUsage
                ? estimated
                  ? " · 含估算值"
                  : " · 接口精确值"
                : " · 尚未产生调用"}
              {summary?.model && summary.model !== "fake"
                ? ` · ${summary.model}`
                : ""}
              {demo ? " · 演示模式" : ""}
            </div>
          </div>
          <div className="usage-hero__rate">
            <span>缓存命中率</span>
            <strong>{formatPercent(summary?.cache_hit_rate ?? 0)}</strong>
            <em>
              {formatCompactNumber(summary?.cache_hit_tokens ?? 0)} 命中 /{" "}
              {formatCompactNumber(summary?.input_tokens ?? 0)} 输入
            </em>
          </div>
        </section>

        {hasUsage && summary && (
          <>
            <UsageBar summary={summary} />

            <div className="usage-metrics">
              <div className="usage-metric">
                <span>输入 Token</span>
                <strong>{formatNumber(summary.input_tokens)}</strong>
                <em>
                  缓存 {formatCompactNumber(summary.cache_hit_tokens)} · 未命中{" "}
                  {formatCompactNumber(summary.cache_miss_tokens)}
                </em>
              </div>
              <div className="usage-metric">
                <span>输出 Token</span>
                <strong>{formatNumber(summary.output_tokens)}</strong>
                <em>思考与正文合计</em>
              </div>
              <div className="usage-metric">
                <span>缓存命中</span>
                <strong>{formatNumber(summary.cache_hit_tokens)}</strong>
                <em>{formatPercent(summary.cache_hit_rate, 0)} 的输入来自缓存</em>
              </div>
              <div className="usage-metric">
                <span>累计耗时</span>
                <strong>{formatDuration(summary.duration_ms)}</strong>
                <em>{summary.calls} 次调用</em>
              </div>
            </div>

            <section className="usage-section">
              <div className="usage-section__head">
                <div>
                  <h3>按阶段</h3>
                  <p>每次调用都会归入发起它的创作阶段。</p>
                </div>
                <span>TOKENS BY STAGE</span>
              </div>
              <div className="usage-table-wrap">
                <table className="usage-table">
                  <thead>
                    <tr>
                      <th scope="col">阶段</th>
                      <th scope="col">调用</th>
                      <th scope="col">输入</th>
                      <th scope="col">输出</th>
                      <th scope="col">缓存命中</th>
                      <th scope="col">累计</th>
                    </tr>
                  </thead>
                  <tbody>
                    {summary.by_stage.map((row) => (
                      <StageRow key={row.stage} row={row} />
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="usage-section">
              <div className="usage-section__head">
                <div>
                  <h3>最近调用</h3>
                  <p>最近 {calls.length} 次模型调用的用量与耗时。</p>
                </div>
                <span>RECENT CALLS</span>
              </div>
              <ol className="usage-calls">
                {calls.map((call) => (
                  <CallRow key={call.id} call={call} />
                ))}
              </ol>
            </section>
          </>
        )}

        {!hasUsage && (
          <div className="usage-empty">
            <span className="usage-empty__mark">量</span>
            <h3>还没有用量记录</h3>
            <p>
              和编辑聊几句，或生成一次梗概。每次模型返回后，这里会累计输入、输出、
              缓存命中与耗时。
            </p>
          </div>
        )}

        <p className="usage-note">
          真实调用取模型接口返回的 usage 字段；演示模式或接口未返回用量时按字符估算，
          并以「估算」标记。缓存命中率 = 缓存读取 Token / 输入 Token。
        </p>
      </div>
    </Modal>
  );
}
