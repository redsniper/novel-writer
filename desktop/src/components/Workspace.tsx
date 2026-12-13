import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type {
  AppConfig,
  ChatMessage,
  JobRecord,
  ProjectState,
  StageName,
  UsageCall,
  UsageReport,
  UsageSummary,
} from "../lib/types";
import { api, ApiError } from "../lib/api";
import { useSessionStream } from "../lib/useSessionStream";
import {
  formatCompactNumber,
  formatNumber,
  formatPercent,
  stageIndex,
} from "../lib/format";
import { STAGES } from "../lib/types";
import { Icon } from "./Icons";
import { Badge, Button, IconButton } from "./ui";
import { StageRail } from "./StageRail";
import { ChatPanel } from "./ChatPanel";
import { WritingGuidanceDialog } from "./WritingGuidanceDialog";
import { TokenUsageDialog } from "./TokenUsageDialog";
import { IdeasStage } from "./stage/IdeasStage";
import { OverviewStage } from "./stage/OverviewStage";
import { CharactersStage } from "./stage/CharactersStage";
import { OutlineStage } from "./stage/OutlineStage";
import { ChaptersStage } from "./stage/ChaptersStage";
import { ProofreadStage } from "./stage/ProofreadStage";
import { PublishStage } from "./stage/PublishStage";
import type { StageActions } from "./stage/types";

const ACTIVE_STATUSES = new Set(["queued", "running"]);

function apiMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const detail = error.detail ? ` ${error.detail.slice(0, 420)}` : "";
    return `${error.message}${detail}`;
  }
  return error instanceof Error ? error.message : "操作失败。";
}

export function Workspace({
  session,
  config,
  onSession,
  onHome,
  notify,
}: {
  session: ProjectState;
  config: AppConfig | null;
  onSession: (state: ProjectState) => void;
  onHome: () => void;
  notify: (message: string, tone?: "info" | "error" | "success") => void;
}) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [jobs, setJobs] = useState<JobRecord[]>([]);
  const [activeStage, setActiveStage] = useState<StageName>(session.stage);
  const [busy, setBusy] = useState(false);
  const [chatOpen, setChatOpen] = useState(true);
  const [guidanceOpen, setGuidanceOpen] = useState(false);
  const [usageOpen, setUsageOpen] = useState(false);
  const [usage, setUsage] = useState<UsageReport | null>(null);
  const [streamText, setStreamText] = useState("");
  const [streamJobId, setStreamJobId] = useState("");
  const sessionRef = useRef(session);
  const streamJobRef = useRef("");
  const handledJobs = useRef(new Set<string>());

  sessionRef.current = session;
  streamJobRef.current = streamJobId;

  const activeJob = useMemo(
    () => jobs.find((job) => ACTIVE_STATUSES.has(job.status)) || null,
    [jobs],
  );

  const refresh = useCallback(async () => {
    try {
      const [next, nextMessages, nextJobs, nextUsage] = await Promise.all([
        api.getSession(sessionRef.current.id),
        api.getMessages(sessionRef.current.id),
        api.getJobs(sessionRef.current.id),
        api.getUsage(sessionRef.current.id),
      ]);
      onSession(next);
      setMessages(nextMessages);
      setJobs(nextJobs);
      setUsage(nextUsage);
    } catch (error) {
      notify(apiMessage(error), "error");
    }
  }, [notify, onSession]);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const [nextMessages, nextJobs, nextUsage] = await Promise.all([
          api.getMessages(session.id),
          api.getJobs(session.id),
          api.getUsage(session.id),
        ]);
        if (!cancelled) {
          setMessages(nextMessages);
          setJobs(nextJobs);
          setUsage(nextUsage);
        }
      } catch (error) {
        if (!cancelled) notify(apiMessage(error), "error");
      }
    }
    void load();
    setActiveStage(session.stage);
    setStreamText("");
    setStreamJobId("");
    setUsage(null);
    return () => {
      cancelled = true;
    };
  }, [session.id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const record = session.stages[activeStage];
    if (!record || record.status === "locked") setActiveStage(session.stage);
  }, [session.stage, session.stages, activeStage]);

  const handleStreamEvent = useCallback(
    (event: { type: string; data: Record<string, unknown> }) => {
      const data = event.data;
      if (event.type === "snapshot") {
        if (data.state) onSession(data.state as ProjectState);
        if (Array.isArray(data.jobs)) setJobs(data.jobs as JobRecord[]);
        if (data.usage) setUsage(data.usage as UsageReport);
        // A reply may have landed while the stream was disconnected; the
        // snapshot's recent events are intentionally lossy, so re-read the
        // persisted transcript.
        void api
          .getMessages(sessionRef.current.id)
          .then(setMessages)
          .catch(() => undefined);
        return;
      }
      if (event.type === "usage" && data.summary) {
        const summary = data.summary as UsageSummary;
        const call = data.call as UsageCall | undefined;
        setUsage((current) => ({
          summary,
          calls: call
            ? [
                call,
                ...(current?.calls ?? []).filter((item) => item.id !== call.id),
              ].slice(0, 50)
            : (current?.calls ?? []),
        }));
        return;
      }
      if (event.type === "state" && data.state) {
        onSession(data.state as ProjectState);
        return;
      }
      if (event.type === "message" && data.message) {
        const message = data.message as ChatMessage;
        setMessages((current) => {
          if (current.some((item) => item.id === message.id)) return current;
          const tempIndex = current.findIndex(
            (item) =>
              item.id.startsWith("temp-") &&
              item.role === message.role &&
              item.content === message.content,
          );
          if (tempIndex >= 0) {
            const next = [...current];
            next[tempIndex] = message;
            return next;
          }
          return [...current, message];
        });
        if (message.role === "assistant" && message.job_id === streamJobRef.current) {
          setStreamText("");
        }
        return;
      }
      if (event.type === "job" && data.job) {
        const job = data.job as JobRecord;
        setJobs((current) => {
          const index = current.findIndex((item) => item.id === job.id);
          if (index < 0) return [job, ...current];
          const next = [...current];
          next[index] = job;
          return next;
        });
        if (ACTIVE_STATUSES.has(job.status)) {
          if (job.kind === "chat") {
            setStreamJobId(job.id);
            streamJobRef.current = job.id;
          }
        } else if (job.id === streamJobRef.current) {
          setStreamText("");
          setStreamJobId("");
          streamJobRef.current = "";
        }
        if (!ACTIVE_STATUSES.has(job.status) && !handledJobs.current.has(job.id)) {
          handledJobs.current.add(job.id);
          if (job.status === "failed") {
            notify(job.error || `${job.title}失败。`, "error");
          } else if (job.status === "succeeded") {
            if (job.kind !== "chat") notify(`${job.title}完成。`, "success");
          }
          window.setTimeout(() => void refresh(), 250);
        }
        return;
      }
      if (event.type === "delta" && data.text) {
        if (!data.job_id || data.job_id === streamJobRef.current) {
          setStreamText((current) => current + String(data.text));
        }
        return;
      }
      if (event.type === "log" && data.message) {
        const jobId = String(data.job_id || "");
        setJobs((current) =>
          current.map((job) =>
            job.id === jobId ? { ...job, message: String(data.message) } : job,
          ),
        );
        return;
      }
      if (event.type === "error" && data.message) {
        notify(String(data.message), "error");
      }
    },
    [notify, onSession, refresh],
  );

  useSessionStream(session.id, handleStreamEvent);

  function mergeJob(job: JobRecord) {
    setJobs((current) => {
      const index = current.findIndex((item) => item.id === job.id);
      if (index < 0) return [job, ...current];
      const next = [...current];
      next[index] = job;
      return next;
    });
  }

  async function perform<T>(
    action: () => Promise<T>,
    success?: string,
  ): Promise<T | null> {
    setBusy(true);
    try {
      const result = await action();
      if (success) notify(success, "success");
      return result;
    } catch (error) {
      notify(apiMessage(error), "error");
      return null;
    } finally {
      setBusy(false);
    }
  }

  function nextStageAfter(stage: StageName): StageName {
    const index = STAGES.findIndex((item) => item.key === stage);
    return STAGES[Math.min(index + 1, STAGES.length - 1)].key;
  }

  const actions: StageActions = {
    saveBrief: (brief) =>
      perform(async () => {
        const state = await api.saveBrief(session.id, brief);
        onSession(state);
        return state;
      }, "需求已保存。"),
    saveOverview: (overview) =>
      perform(async () => {
        const state = await api.saveOverview(session.id, overview);
        onSession(state);
        return state;
      }, "梗概已保存。"),
    saveCharacters: (bundle) =>
      perform(async () => {
        const state = await api.saveCharacters(session.id, bundle);
        onSession(state);
        return state;
      }, "人物表已保存。"),
    saveOutline: (outline) =>
      perform(async () => {
        const state = await api.saveOutline(session.id, outline);
        onSession(state);
        return state;
      }, "章纲已保存。"),
    saveChapter: (number, text) =>
      perform(async () => {
        const state = await api.saveChapter(session.id, number, text);
        onSession(state);
        return state;
      }, "正文已保存。"),
    approve: (stage) =>
      perform(async () => {
        const state = await api.approveStage(session.id, stage);
        onSession(state);
        setActiveStage(nextStageAfter(stage));
        return state;
      }, `${STAGES.find((item) => item.key === stage)?.label || "阶段"}已确认。`),
    reopen: (stage) =>
      perform(async () => {
        if (
          !window.confirm(
            "重新打开会锁住后续阶段，已有的稿件会保留。确定要回到这一步吗？",
          )
        ) {
          return null;
        }
        const state = await api.reopenStage(session.id, stage);
        onSession(state);
        setActiveStage(stage);
        notify("阶段已重新打开。", "success");
        return state;
      }),
    generateStage: (stage, feedback = "") =>
      perform(async () => {
        const result = await api.generateStage(session.id, stage, feedback);
        mergeJob(result.job);
        setActiveStage(stage);
        return result.job;
      }, "已开始生成。"),
    generateChapter: (number, feedback = "") =>
      perform(async () => {
        const result = await api.generateChapter(session.id, number, feedback);
        mergeJob(result.job);
        return result.job;
      }, "已开始写这一章。"),
    startAudit: () =>
      perform(async () => {
        const result = await api.startAudit(session.id);
        mergeJob(result.job);
        return result.job;
      }, "已开始全书审计。"),
    proofreadChapter: (number, feedback = "") =>
      perform(async () => {
        const result = await api.proofreadChapter(session.id, number, feedback);
        mergeJob(result.job);
        return result.job;
      }, "已开始校对。"),
    acceptProof: (number) =>
      perform(async () => {
        const state = await api.acceptProof(session.id, number);
        onSession(state);
        return state;
      }, "已接受这版校对稿。"),
    exportBook: (format) =>
      perform(async () => api.exportBook(session.id, format)),
  };

  async function sendMessage(text: string): Promise<boolean> {
    const temp: ChatMessage = {
      id: `temp-${Date.now()}`,
      role: "user",
      content: text,
      created_at: new Date().toISOString(),
      questions: [],
      job_id: "",
      kind: "chat",
    };
    setMessages((current) => [...current, temp]);
    try {
      const isIntake =
        session.stage === "ideas" && session.stages.ideas?.status !== "approved";
      const result = isIntake
        ? await api.intake(session.id, text)
        : await api.chat(session.id, text);
      mergeJob(result.job);
      const fresh = await api.getMessages(session.id);
      setMessages(fresh);
      setStreamText("");
      setStreamJobId(result.job.kind === "chat" ? result.job.id : "");
      streamJobRef.current = result.job.kind === "chat" ? result.job.id : "";
      return true;
    } catch (error) {
      setMessages((current) => current.filter((item) => item.id !== temp.id));
      notify(apiMessage(error), "error");
      return false;
    }
  }

  async function cancelJob() {
    if (!activeJob) return;
    try {
      await api.cancelJob(activeJob.id);
      notify("这一笔已停下。", "info");
      await refresh();
    } catch (error) {
      notify(apiMessage(error), "error");
    }
  }

  const publishRecord = session.stages.publish;
  const stageLabel = STAGES.find((item) => item.key === activeStage)?.label;
  const stageHint = STAGES.find((item) => item.key === activeStage)?.hint;
  const currentIndex = stageIndex(activeStage);

  const stageProps = {
    session,
    activeJob,
    busy,
    actions,
    notify,
    refresh,
    goStage: setActiveStage,
    openGuidance: () => setGuidanceOpen(true),
  };

  return (
    <div className="workspace-shell">
      <div className="titlebar workspace-titlebar">
        <div className="workspace-titlebar__left">
          <IconButton label="回到书桌" onClick={onHome}>
            <Icon name="arrow-left" />
          </IconButton>
          <div className="workspace-title">
            <span className="workspace-title__name">{session.title}</span>
            <span className="workspace-title__meta">
              {stageLabel} · {stageHint}
            </span>
          </div>
        </div>
        <div className="workspace-titlebar__right">
          <div className="workspace-stat">
            <strong>{formatNumber(session.word_count)}</strong>
            <span>字</span>
          </div>
          <div className="workspace-stat">
            <strong>{session.written_chapters}</strong>
            <span>/ {session.planned_chapters || "—"} 章</span>
          </div>
          <button
            type="button"
            className="usage-chip"
            onClick={() => setUsageOpen(true)}
            aria-label="查看本书 Token 用量"
            title="本书累计 Token 用量"
          >
            <span className="usage-chip__mark" aria-hidden="true">
              量
            </span>
            <span className="usage-chip__text">
              <strong>
                {usage ? formatCompactNumber(usage.summary.total_tokens) : "—"}
              </strong>
              <em>
                {usage && usage.summary.calls > 0
                  ? `TOKENS · ${formatPercent(usage.summary.cache_hit_rate, 0)} 缓存`
                  : "TOKENS"}
              </em>
            </span>
            {activeJob && (
              <span className="usage-chip__pulse" aria-hidden="true" />
            )}
          </button>
          <Button
            variant="ghost"
            size="sm"
            icon={<Icon name="edit" size={15} />}
            onClick={() => setGuidanceOpen(true)}
          >
            写作约束
            {session.negative_count + session.reference_sample_count > 0
              ? ` · ${session.negative_count + session.reference_sample_count}`
              : ""}
          </Button>
          {config?.fake_llm && <Badge tone="gold">演示</Badge>}
          <Button
            variant="ghost"
            size="sm"
            icon={<Icon name="download" size={15} />}
            disabled={publishRecord?.status === "locked"}
            onClick={() => setActiveStage("publish")}
          >
            付梓
          </Button>
          {!chatOpen && (
            <Button
              variant="secondary"
              size="sm"
              icon={<Icon name="book" size={15} />}
              onClick={() => setChatOpen(true)}
            >
              找编辑
            </Button>
          )}
        </div>
      </div>

      <div className={`workspace-grid ${chatOpen ? "" : "workspace-grid--no-chat"}`}>
        <StageRail
          session={session}
          active={activeStage}
          onSelect={(stage) => setActiveStage(stage)}
        />
        <main className="stage-main">
          <div className="stage-main__scroll">
            <div className="stage-heading">
              <div>
                <div className="stage-kicker">
                  <span>{String(currentIndex + 1).padStart(2, "0")}</span>
                  <em>{STAGES[currentIndex]?.english}</em>
                </div>
                <h1>{stageLabel}</h1>
                <p>{stageHint}</p>
              </div>
              <div className="stage-heading__side">
                {session.stages[activeStage]?.status === "review" && (
                  <Badge tone="red">待你确认</Badge>
                )}
                {session.stages[activeStage]?.status === "approved" && (
                  <Badge tone="green">已确认</Badge>
                )}
                {session.stages[activeStage]?.status === "generating" && (
                  <Badge tone="gold">进行中</Badge>
                )}
              </div>
            </div>

            {session.stages[activeStage]?.status === "failed" &&
              session.stages[activeStage]?.error && (
                <div className="stage-error">
                  <strong>上一次尝试没有完成</strong>
                  <span>{session.stages[activeStage].error}</span>
                </div>
              )}

            {activeStage === "ideas" && <IdeasStage {...stageProps} />}
            {activeStage === "overview" && <OverviewStage {...stageProps} />}
            {activeStage === "characters" && <CharactersStage {...stageProps} />}
            {activeStage === "outline" && <OutlineStage {...stageProps} />}
            {activeStage === "chapters" && <ChaptersStage {...stageProps} />}
            {activeStage === "proofread" && <ProofreadStage {...stageProps} />}
            {activeStage === "publish" && <PublishStage {...stageProps} />}
          </div>
        </main>

        {chatOpen && (
          <ChatPanel
            session={session}
            messages={messages}
            activeJob={activeJob}
            streamText={streamText}
            stage={session.stage}
            busy={busy}
            onSend={sendMessage}
            onCancel={() => void cancelJob()}
            onClose={() => setChatOpen(false)}
          />
        )}
      </div>

      <WritingGuidanceDialog
        open={guidanceOpen}
        session={session}
        blocked={Boolean(activeJob)}
        onClose={() => setGuidanceOpen(false)}
        onSaved={onSession}
        notify={notify}
      />
      <TokenUsageDialog
        open={usageOpen}
        report={usage}
        demo={Boolean(config?.fake_llm)}
        activeJob={activeJob}
        onClose={() => setUsageOpen(false)}
      />
    </div>
  );
}
