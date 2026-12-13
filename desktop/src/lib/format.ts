import type { StageName, StageStatus } from "./types";

export function cx(...values: Array<string | false | null | undefined>): string {
  return values.filter(Boolean).join(" ");
}

export function formatDate(iso: string): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "long",
    day: "numeric",
  }).format(date);
}

export function formatShortDate(iso: string): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
  }).format(date);
}

export function relativeDate(iso: string): string {
  if (!iso) return "";
  const date = new Date(iso).getTime();
  if (Number.isNaN(date)) return iso;
  const delta = Date.now() - date;
  const minute = 60_000;
  const hour = 60 * minute;
  const day = 24 * hour;
  if (delta < minute) return "刚刚";
  if (delta < hour) return `${Math.floor(delta / minute)} 分钟前`;
  if (delta < day) return `${Math.floor(delta / hour)} 小时前`;
  if (delta < 7 * day) return `${Math.floor(delta / day)} 天前`;
  return formatDate(iso);
}

export function countWords(text: string, language = "zh-CN"): number {
  if (!text) return 0;
  const cjk = (text.match(/[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/g) || []).length;
  const latin = (text.match(/[A-Za-z0-9]+(?:['\-][A-Za-z0-9]+)*/g) || []).length;
  return language === "en" ? latin : cjk + latin;
}

export function formatNumber(value: number): string {
  return new Intl.NumberFormat("zh-CN").format(value || 0);
}

export function formatCompactNumber(value: number): string {
  const number = value || 0;
  if (Math.abs(number) < 10000) return formatNumber(number);
  return new Intl.NumberFormat("zh-CN", {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(number);
}

export function formatPercent(rate: number, digits = 1): string {
  if (!Number.isFinite(rate)) return "0%";
  return `${(rate * 100).toFixed(digits)}%`;
}

export function formatDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) return "—";
  if (ms < 1) return "<1 ms";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} s`;
  const minutes = Math.floor(ms / 60_000);
  const seconds = Math.round((ms % 60_000) / 1000);
  return `${minutes} 分 ${seconds} 秒`;
}

export function formatClock(iso: string): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export const STAGE_STATUS_LABELS: Record<StageStatus, string> = {
  locked: "未解锁",
  ready: "待开始",
  generating: "进行中",
  review: "待确认",
  approved: "已确认",
  failed: "需重试",
};

export const STAGE_NUMBERS: Record<StageName, string> = {
  ideas: "一",
  overview: "二",
  characters: "三",
  outline: "四",
  chapters: "五",
  proofread: "六",
  publish: "七",
};

export function stageIndex(stage: StageName): number {
  return ["ideas", "overview", "characters", "outline", "chapters", "proofread", "publish"].indexOf(
    stage,
  );
}

export function truncate(text: string, limit: number): string {
  if (!text) return "";
  return text.length > limit ? `${text.slice(0, limit)}…` : text;
}

export function toLines(value: string): string[] {
  return value
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

export function fromLines(values: string[]): string {
  return (values || []).join("\n");
}

export function splitTags(value: string): string[] {
  return value
    .split(/[，,、;；\n]/)
    .map((item) => item.trim())
    .filter(Boolean);
}
