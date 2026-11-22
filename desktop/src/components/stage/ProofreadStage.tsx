import { useEffect, useMemo, useState } from "react";
import type {
  ChapterDraft,
  ConsistencyAudit,
  ProofreadResult,
} from "../../lib/types";
import { api, ApiError } from "../../lib/api";
import { cx, formatNumber } from "../../lib/format";
import { Button, EmptyState, TextArea } from "../ui";
import { GenerationNotice, StageStateNote } from "./StageShared";
import type { StageProps } from "./types";

export function ProofreadStage({
  session,
  busy,
  activeJob,
  actions,
  notify,
  refresh,
}: StageProps) {
  const [audit, setAudit] = useState<ConsistencyAudit | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [chapter, setChapter] = useState<ChapterDraft | null>(null);
  const [proof, setProof] = useState<ProofreadResult | null>(null);
  const [feedback, setFeedback] = useState("");
  const [loading, setLoading] = useState(false);
  const approved = session.stages.proofread?.status === "approved";
  const chaptersApproved = session.stages.chapters?.status === "approved";
  const selectedMeta = session.chapter_index.find((item) => item.number === selected);
  const allAccepted =
    session.chapter_index.length > 0 &&
    session.chapter_index.every((item) => item.status === "approved");
  const chapterIssues = useMemo(
    () => audit?.issues.filter((issue) => issue.chapter_number === selected) || [],
    [audit, selected],
  );

  useEffect(() => {
    if (selected === null && session.chapter_index.length > 0) {
      const next =
        session.chapter_index.find((item) => item.status !== "approved") ||
        session.chapter_index[0];
      setSelected(next.number);
    }
  }, [selected, session.chapter_index]);

  useEffect(() => {
    let cancelled = false;
    if (!chaptersApproved) return;
    setLoading(true);
    Promise.all([
      api.getAudit(session.id).catch((error) => {
        if (error instanceof ApiError && error.status === 404) return null;
        throw error;
      }),
      selected ? api.getChapter(session.id, selected) : Promise.resolve(null),
      selected
        ? api.getProof(session.id, selected).catch((error) => {
            if (error instanceof ApiError && error.status === 404) return null;
            throw error;
          })
        : Promise.resolve(null),
    ])
      .then(([auditValue, chapterValue, proofValue]) => {
        if (cancelled) return;
        setAudit(auditValue);
        setChapter(chapterValue);
        setProof(proofValue);
      })
      .catch((error) => {
        if (!cancelled) notify(error instanceof Error ? error.message : "读取校对数据失败。", "error");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [session.id, session.revision, selected, chaptersApproved, notify]);

  async function auditAll() {
    const job = await actions.startAudit();
    if (job) notify("全书审计开始。", "success");
  }

  async function proofread() {
    if (!selected) return;
    const job = await actions.proofreadChapter(selected, feedback);
    if (job) setFeedback("");
  }

  async function accept() {
    if (!selected) return;
    const state = await actions.acceptProof(selected);
    if (state) {
      await refresh();
      notify("校对稿已并入正文。", "success");
    }
  }

  if (!chaptersApproved) {
    return (
      <div className="stage-body">
        <EmptyState
          seal="校"
          title="正文还没有确认"
          description="所有章节写完并确认后，才能进入全书审计与校对。"
        />
      </div>
    );
  }

  return (
    <div className="stage-body proof-stage">
      <StageStateNote
        status={session.stages.proofread?.status || "ready"}
        approvedText="校对已确认。可以去发布页导出成书。"
        reviewText="逐章接受校对稿，并处理全书审计提出的问题。"
      />
      <GenerationNotice
        job={activeJob}
        label={activeJob?.kind === "proofread_audit" ? "正在审计全书" : "正在校对"}
      />

      <div className="audit-banner">
        <div>
          <div className="eyebrow">CONSISTENCY AUDIT</div>
          <h2>{audit ? "全书审计" : "先做一次全书体检"}</h2>
          <p>
            {audit
              ? audit.summary
              : "把章节摘要、时间线、人物知识与伏笔矩阵放在一起，找出跨章矛盾，再逐章修。"}
          </p>
        </div>
        <div className="audit-banner__side">
          {audit ? (
            <>
              <div className="audit-count">
                <strong>{audit.issues.length}</strong>
                <span>个待看问题</span>
              </div>
              <Button variant="ghost" size="sm" disabled={Boolean(activeJob)} onClick={() => void auditAll()}>
                重新审计
              </Button>
            </>
          ) : (
            <Button
              variant="seal"
              loading={busy}
              disabled={Boolean(activeJob)}
              onClick={() => void auditAll()}
            >
              开始全书审计
            </Button>
          )}
        </div>
      </div>

      <div className="proof-layout">
        <aside className="proof-nav">
          <div className="proof-nav__head">章节</div>
          {session.chapter_index.map((meta) => (
            <button
              key={meta.number}
              className={cx("proof-nav__item", selected === meta.number && "is-active")}
              onClick={() => setSelected(meta.number)}
            >
              <span>{String(meta.number).padStart(2, "0")}</span>
              <span>
                <strong>{meta.title}</strong>
                <em>
                  {meta.status === "approved"
                    ? "已接受校对"
                    : meta.proofread_accepted
                      ? "校对中"
                      : "待校对"}
                </em>
              </span>
              {meta.status === "approved" && <i>✓</i>}
            </button>
          ))}
        </aside>

        <div className="proof-main">
          {chapter ? (
            <>
              <div className="proof-head">
                <div>
                  <div className="eyebrow">CHAPTER {chapter.number}</div>
                  <h2>{chapter.title}</h2>
                  <p>
                    {formatNumber(chapter.word_count)} 字 · 修订 {chapter.revision}
                  </p>
                </div>
                <div className="proof-head__actions">
                  {proof?.accepted ? (
                    <span className="accepted-stamp">已接受</span>
                  ) : (
                    <>
                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={Boolean(activeJob)}
                        onClick={() => void proofread()}
                      >
                        {proof ? "重新校对" : "校对本章"}
                      </Button>
                      {proof && (
                        <Button
                          variant="seal"
                          size="sm"
                          loading={busy}
                          disabled={Boolean(activeJob)}
                          icon={<span className="brush-mark">收</span>}
                          onClick={() => void accept()}
                        >
                          接受修订
                        </Button>
                      )}
                    </>
                  )}
                </div>
              </div>

              {chapterIssues.length > 0 && (
                <div className="issue-list">
                  <div className="issue-list__head">审计提示 · 本章</div>
                  {chapterIssues.map((issue) => (
                    <div key={issue.id} className="issue-item">
                      <span className={`severity severity--${issue.severity}`}>{issue.severity}</span>
                      <div>
                        <strong>{issue.description}</strong>
                        {issue.suggestion && <p>{issue.suggestion}</p>}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {proof?.accepted && (
                <div className="proof-final">
                  <div className="proof-pane__label">定稿</div>
                  <div className="proof-pane__text">{chapter.text}</div>
                </div>
              )}

              {proof && !proof.accepted && (
                <div className="proof-diff">
                  <div className="proof-pane">
                    <div className="proof-pane__label">原稿</div>
                    <div className="proof-pane__text">{chapter.text}</div>
                  </div>
                  <div className="proof-pane proof-pane--revised">
                    <div className="proof-pane__label">校对稿</div>
                    <div className="proof-pane__text">{proof.revised_text}</div>
                  </div>
                </div>
              )}

              {proof && !proof.accepted && (
                <div className="proof-notes">
                  <div>
                    <strong>修改说明</strong>
                    <p>{proof.change_summary}</p>
                  </div>
                  <div>
                    <strong>校对问题 · {proof.issues.length}</strong>
                    {proof.issues.map((issue) => (
                      <p key={issue.id} className="proof-note-line">
                        <span className={`severity severity--${issue.severity}`}>{issue.severity}</span>
                        {issue.description}
                      </p>
                    ))}
                  </div>
                </div>
              )}

              {!proof && !loading && (
                <div className="proof-original">
                  <div className="proof-pane__label">当前正文</div>
                  <div className="proof-pane__text">{chapter.text}</div>
                  <div className="proof-action-row">
                    <TextArea
                      value={feedback}
                      onChange={(event) => setFeedback(event.target.value)}
                      rows={2}
                      placeholder="给校对提一个要求，例如：保留这个结尾，只修连续性和重复句。"
                    />
                    <Button
                      variant="seal"
                      loading={busy}
                      disabled={Boolean(activeJob)}
                      onClick={() => void proofread()}
                    >
                      开始校对本章
                    </Button>
                  </div>
                </div>
              )}

              {loading && <p className="muted">正在读取校对稿…</p>}
            </>
          ) : (
            <p className="muted">选择一章查看校对。</p>
          )}
        </div>
      </div>

      <div className="stage-footer">
        <div className="stage-footer__note">
          {approved
            ? "校对已确认。可以导出成书。"
            : allAccepted
              ? "所有章节都已接受校对稿，可以确认进入发布。"
              : `还有 ${session.chapter_index.filter((item) => item.status !== "approved").length} 章未接受校对。`}
        </div>
        <div className="stage-footer__actions">
          {approved ? (
            <Button variant="secondary" onClick={() => void actions.reopen("proofread")}>
              重新打开校对
            </Button>
          ) : (
            <Button
              variant="seal"
              icon={<span className="brush-mark">定</span>}
              loading={busy}
              disabled={!allAccepted || Boolean(activeJob)}
              onClick={() => void actions.approve("proofread")}
            >
              确认校对并付梓
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
