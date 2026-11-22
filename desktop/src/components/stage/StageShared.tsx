import type { JobRecord } from "../../lib/types";
import { STAGE_STATUS_LABELS } from "../../lib/format";
import { Badge, ProgressBar } from "../ui";

export function GenerationNotice({
  job,
  label,
}: {
  job: JobRecord | null;
  label?: string;
}) {
  if (!job || !["queued", "running"].includes(job.status)) return null;
  return (
    <div className="generation-notice">
      <div className="generation-notice__head">
        <span className="ink-pulse" />
        <strong>{label || job.title}</strong>
        <Badge tone="gold">进行中</Badge>
        <span className="generation-notice__pct">{job.progress || 0}%</span>
      </div>
      <ProgressBar value={job.progress || 4} />
      <p>{job.message || "正在落笔…"}</p>
    </div>
  );
}

export function StageStateNote({
  status,
  approvedText,
  reviewText,
}: {
  status: string;
  approvedText: string;
  reviewText: string;
}) {
  if (status === "approved") {
    return (
      <div className="state-note state-note--approved">
        <Badge tone="green">已确认</Badge>
        <span>{approvedText}</span>
      </div>
    );
  }
  if (status === "review") {
    return (
      <div className="state-note state-note--review">
        <Badge tone="red">待确认</Badge>
        <span>{reviewText}</span>
      </div>
    );
  }
  return null;
}

export function statusText(status: string): string {
  return STAGE_STATUS_LABELS[status as keyof typeof STAGE_STATUS_LABELS] || status;
}
