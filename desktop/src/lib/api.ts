import type {
  AppConfig,
  ChapterDraft,
  CharacterBundle,
  ChatMessage,
  ConsistencyAudit,
  ExportResult,
  JobRecord,
  OutlineBundle,
  ProjectState,
  ProjectSummary,
  ProofreadResult,
  StoryBrief,
  StoryOverview,
  UsageReport,
  WritingGuidance,
} from "./types";

interface Bridge {
  apiBase: string;
  token: string;
  version: string;
  platform: string;
  saveExport: (
    sourcePath: string,
    suggestedName: string,
  ) => Promise<{ ok: boolean; path?: string; canceled?: boolean; error?: string }>;
  openDataDir: () => Promise<void>;
}

declare global {
  interface Window {
    novelWriter?: Bridge;
  }
}

const bridge = window.novelWriter;
export const API_BASE =
  bridge?.apiBase ||
  (import.meta.env.VITE_API_BASE as string | undefined) ||
  "http://127.0.0.1:8765/api";
export const TOKEN =
  bridge?.token || (import.meta.env.VITE_API_TOKEN as string | undefined) || "";

export class ApiError extends Error {
  code: string;
  status: number;
  detail: string;

  constructor(message: string, status = 0, code = "NETWORK", detail = "") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${TOKEN}`);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  } catch (error) {
    throw new ApiError(
      "无法连接本地创作服务。请确认应用后端已启动。",
      0,
      "NETWORK",
      String(error),
    );
  }
  if (!response.ok) {
    let payload: { message?: string; code?: string; detail?: string } = {};
    try {
      payload = await response.json();
    } catch {
      // Keep the status text fallback.
    }
    throw new ApiError(
      payload.message || response.statusText || "请求失败。",
      response.status,
      payload.code || "HTTP_ERROR",
      payload.detail || "",
    );
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  getConfig: () => request<AppConfig>("/config"),
  listSessions: () =>
    request<{ sessions: ProjectSummary[] }>("/sessions").then((r) => r.sessions),
  createSession: (seed: string, title: string, language = "zh-CN") =>
    request<{ state: ProjectState }>("/sessions", {
      method: "POST",
      body: JSON.stringify({ seed, title, language }),
    }).then((r) => r.state),
  getSession: (sid: string) =>
    request<{ state: ProjectState }>(`/sessions/${sid}`).then((r) => r.state),
  deleteSession: (sid: string) =>
    request<{ ok: boolean }>(`/sessions/${sid}`, { method: "DELETE" }),
  getMessages: (sid: string) =>
    request<{ messages: ChatMessage[] }>(`/sessions/${sid}/messages`).then(
      (r) => r.messages,
    ),
  getJobs: (sid: string) =>
    request<{ jobs: JobRecord[] }>(`/sessions/${sid}/jobs`).then((r) => r.jobs),
  getUsage: (sid: string, limit = 50) =>
    request<UsageReport>(`/sessions/${sid}/usage?limit=${limit}`),
  getArtifact: <T>(sid: string, kind: string) =>
    request<{ kind: string; artifact: T | null }>(
      `/sessions/${sid}/artifacts/${kind}`,
    ).then((r) => r.artifact),
  getOutline: (sid: string) =>
    request<{ outline: OutlineBundle | null }>(`/sessions/${sid}/outline`).then(
      (r) => r.outline,
    ),
  listChapters: (sid: string) =>
    request<{
      chapters: { meta: ProjectState["chapter_index"][number]; has_draft: boolean }[];
    }>(`/sessions/${sid}/chapters`).then((r) => r.chapters),
  getChapter: (sid: string, number: number) =>
    request<{ chapter: ChapterDraft | null }>(
      `/sessions/${sid}/chapters/${number}`,
    ).then((r) => r.chapter),
  getProof: (sid: string, number: number) =>
    request<{ proof: ProofreadResult | null }>(
      `/sessions/${sid}/chapters/${number}/proof`,
    ).then((r) => r.proof),
  getAudit: (sid: string) =>
    request<{ audit: ConsistencyAudit | null }>(`/sessions/${sid}/audit`).then(
      (r) => r.audit,
    ),
  intake: (sid: string, message: string) =>
    request<{ job: JobRecord }>(`/sessions/${sid}/intake`, {
      method: "POST",
      body: JSON.stringify({ message }),
    }),
  chat: (sid: string, message: string) =>
    request<{ job: JobRecord }>(`/sessions/${sid}/chat`, {
      method: "POST",
      body: JSON.stringify({ message }),
    }),
  generateStage: (sid: string, stage: string, feedback = "") =>
    request<{ job: JobRecord }>(`/sessions/${sid}/stages/${stage}/generate`, {
      method: "POST",
      body: JSON.stringify({ feedback }),
    }),
  approveStage: (sid: string, stage: string) =>
    request<{ state: ProjectState }>(
      `/sessions/${sid}/stages/${stage}/approve`,
      { method: "POST" },
    ).then((r) => r.state),
  reopenStage: (sid: string, stage: string) =>
    request<{ state: ProjectState }>(
      `/sessions/${sid}/stages/${stage}/reopen`,
      { method: "POST" },
    ).then((r) => r.state),
  saveBrief: (sid: string, brief: StoryBrief) =>
    request<{ state: ProjectState }>(`/sessions/${sid}/brief`, {
      method: "PUT",
      body: JSON.stringify({ brief }),
    }).then((r) => r.state),
  saveOverview: (sid: string, overview: StoryOverview) =>
    request<{ state: ProjectState }>(`/sessions/${sid}/overview`, {
      method: "PUT",
      body: JSON.stringify({ overview }),
    }).then((r) => r.state),
  saveCharacters: (sid: string, characters: CharacterBundle) =>
    request<{ state: ProjectState }>(`/sessions/${sid}/characters`, {
      method: "PUT",
      body: JSON.stringify({ characters }),
    }).then((r) => r.state),
  saveOutline: (sid: string, outline: OutlineBundle) =>
    request<{ state: ProjectState }>(`/sessions/${sid}/outline`, {
      method: "PUT",
      body: JSON.stringify({ outline }),
    }).then((r) => r.state),
  getGuidance: (sid: string) =>
    request<{ guidance: WritingGuidance }>(`/sessions/${sid}/guidance`).then(
      (r) => r.guidance,
    ),
  saveGuidance: (sid: string, guidance: WritingGuidance) =>
    request<{ state: ProjectState; guidance: WritingGuidance }>(
      `/sessions/${sid}/guidance`,
      { method: "PUT", body: JSON.stringify({ guidance }) },
    ),
  generateChapter: (sid: string, number: number, feedback = "") =>
    request<{ job: JobRecord }>(
      `/sessions/${sid}/chapters/${number}/generate`,
      { method: "POST", body: JSON.stringify({ feedback }) },
    ),
  saveChapter: (sid: string, number: number, text: string) =>
    request<{ state: ProjectState }>(`/sessions/${sid}/chapters/${number}`, {
      method: "PUT",
      body: JSON.stringify({ text }),
    }).then((r) => r.state),
  startAudit: (sid: string) =>
    request<{ job: JobRecord }>(`/sessions/${sid}/proofread/audit`, {
      method: "POST",
    }),
  proofreadChapter: (sid: string, number: number, feedback = "") =>
    request<{ job: JobRecord }>(
      `/sessions/${sid}/chapters/${number}/proofread`,
      { method: "POST", body: JSON.stringify({ feedback }) },
    ),
  acceptProof: (sid: string, number: number) =>
    request<{ state: ProjectState }>(
      `/sessions/${sid}/chapters/${number}/accept-proof`,
      { method: "POST" },
    ).then((r) => r.state),
  exportBook: (sid: string, format: "txt" | "pdf" | "epub") =>
    request<ExportResult>(`/sessions/${sid}/exports`, {
      method: "POST",
      body: JSON.stringify({ format }),
    }),
  cancelJob: (jobId: string) =>
    request<{ job: JobRecord }>(`/jobs/${jobId}/cancel`, { method: "POST" }),
};

export async function saveExportFile(
  result: ExportResult,
  sessionId: string,
): Promise<string | null> {
  if (bridge) {
    const saved = await bridge.saveExport(result.file_path, result.filename);
    if (saved.ok && saved.path) return saved.path;
    if (saved.canceled) return null;
    throw new ApiError(saved.error || "保存文件失败。", 0, "SAVE_FAILED");
  }
  // Browser fallback: authenticated blob download.
  const response = await fetch(
    `${API_BASE}/sessions/${sessionId}/exports/${encodeURIComponent(result.filename)}`,
    { headers: { Authorization: `Bearer ${TOKEN}` } },
  );
  if (!response.ok) throw new ApiError("下载失败。", response.status, "DOWNLOAD_FAILED");
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = result.filename;
  anchor.click();
  URL.revokeObjectURL(url);
  return result.filename;
}

export const bridgeInfo = bridge;
