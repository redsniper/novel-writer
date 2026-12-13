import { useEffect, useMemo, useState } from "react";
import type { ChapterDraft, OutlineBundle } from "../../lib/types";
import { api } from "../../lib/api";
import { countWords, cx, formatNumber } from "../../lib/format";
import { Button, EmptyState, Field, TextArea, TextInput } from "../ui";
import { GenerationNotice } from "./StageShared";
import type { StageProps } from "./types";

export function ChaptersStage({
  session,
  busy,
  activeJob,
  actions,
  notify,
  refresh,
  openGuidance,
}: StageProps) {
  const [outline, setOutline] = useState<OutlineBundle | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [chapter, setChapter] = useState<ChapterDraft | null>(null);
  const [text, setText] = useState("");
  const [dirty, setDirty] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [loading, setLoading] = useState(false);
  const approved = session.stages.chapters?.status === "approved";

  const nextPlanned = session.chapter_index.find((item) => item.status === "planned");
  const selectedMeta = session.chapter_index.find((item) => item.number === selected);
  const plan = outline?.chapters.find((item) => item.number === selected);
  const words = countWords(text, session.language);
  const target = plan?.target_words || 0;
  const allWritten = session.chapter_index.length > 0 && session.written_chapters >= session.planned_chapters;

  useEffect(() => {
    let cancelled = false;
    api
      .getOutline(session.id)
      .then((value) => {
        if (cancelled) return;
        setOutline(value);
        if (selected === null) {
          const first = value?.chapters.find((item) => item.number === nextPlanned?.number);
          setSelected(first?.number ?? value?.chapters[0]?.number ?? 1);
        }
      })
      .catch(() => {
        if (!cancelled) setOutline(null);
      });
    return () => {
      cancelled = true;
    };
  }, [session.id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (selected === null && session.chapter_index.length > 0) {
      setSelected(nextPlanned?.number ?? session.chapter_index[session.chapter_index.length - 1].number);
    }
  }, [selected, session.chapter_index, nextPlanned]);

  useEffect(() => {
    if (selected === null) return;
    let cancelled = false;
    if (dirty) return;
    const meta = session.chapter_index.find((item) => item.number === selected);
    if (meta?.status === "planned") {
      setChapter(null);
      setText("");
      setLoading(false);
      return () => {
        cancelled = true;
      };
    }
    setLoading(true);
    api
      .getChapter(session.id, selected)
      .then((value) => {
        if (!cancelled) {
          setChapter(value);
          setText(value?.text ?? "");
          setDirty(false);
        }
      })
      .catch((error) => {
        if (cancelled) return;
        notify(error instanceof Error ? error.message : "读取章节失败。", "error");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selected, session.id, session.revision]); // eslint-disable-line react-hooks/exhaustive-deps

  const toc = useMemo(() => {
    const acts = new Map<number, typeof session.chapter_index>();
    for (const meta of session.chapter_index) {
      const planItem = outline?.chapters.find((item) => item.number === meta.number);
      const act = planItem?.act || 1;
      const list = acts.get(act) || [];
      list.push(meta);
      acts.set(act, list);
    }
    return [...acts.entries()].sort(([a], [b]) => a - b);
  }, [session.chapter_index, outline]);

  async function selectChapter(number: number) {
    if (number === selected) return;
    if (dirty && !window.confirm("当前章节有未保存的修改，切换会丢失。继续吗？")) return;
    setDirty(false);
    setSelected(number);
  }

  async function save() {
    if (!selected) return;
    const state = await actions.saveChapter(selected, text);
    if (state) {
      setDirty(false);
      await refresh();
    }
  }

  async function generate(number: number) {
    if (dirty && !window.confirm("当前章节有未保存的修改，生成新稿会丢弃它们。继续吗？")) return;
    const meta = session.chapter_index.find((item) => item.number === number);
    if (meta && meta.status !== "planned") {
      if (!window.confirm(`第 ${number} 章已经写过，重新生成会覆盖当前稿。继续吗？`)) return;
    }
    if (dirty) setDirty(false);
    const job = await actions.generateChapter(number, feedback);
    if (job) setFeedback("");
  }

  if (session.chapter_index.length === 0) {
    return (
      <div className="stage-body">
        <EmptyState
          seal="笔"
          title="章纲还没有确认"
          description="确认五幕章纲后，这里会出现章节目录。"
        />
      </div>
    );
  }

  return (
    <div className="stage-body chapters-stage">
      <GenerationNotice
        job={activeJob}
        label={selected ? `正在写第 ${selected} 章` : "正在写正文"}
      />
      <div className="chapter-workbench">
        <aside className="chapter-toc">
          <div className="chapter-toc__head">
            <div>
              <div className="eyebrow">MANUSCRIPT</div>
              <h2>目录</h2>
            </div>
            <span>{session.written_chapters}/{session.planned_chapters}</span>
          </div>
          <div className="chapter-toc__list">
            {toc.map(([actNumber, metas]) => (
              <div key={actNumber} className="toc-act">
                <div className="toc-act__title">第{actNumber}幕</div>
                {metas.map((meta) => (
                  <button
                    key={meta.number}
                    className={cx(
                      "toc-item",
                      selected === meta.number && "is-active",
                      `is-${meta.status}`,
                    )}
                    onClick={() => void selectChapter(meta.number)}
                  >
                    <span className="toc-item__num">{String(meta.number).padStart(2, "0")}</span>
                    <span className="toc-item__text">
                      <strong>{meta.title}</strong>
                      <em>
                        {meta.status === "planned"
                          ? "待写"
                          : `${formatNumber(meta.word_count)} 字`}
                      </em>
                    </span>
                    {meta.status === "approved" && <span className="toc-item__check">✓</span>}
                  </button>
                ))}
              </div>
            ))}
          </div>
          <div className="chapter-toc__foot">
            <Button
              size="sm"
              variant="seal"
              icon={<span className="brush-mark">写</span>}
              disabled={Boolean(activeJob) || approved}
              onClick={() => {
                const number = nextPlanned?.number ?? selected ?? 1;
                void generate(number);
              }}
            >
              {nextPlanned ? `写第 ${nextPlanned.number} 章` : "再写一版"}
            </Button>
          </div>
        </aside>

        <div className="chapter-editor">
          <div className="chapter-editor__bar">
            <div>
              <div className="eyebrow">
                {selectedMeta?.status === "planned" ? "NOT STARTED" : `CHAPTER ${selected}`}
              </div>
              <h2>{plan?.title || chapter?.title || `第${selected}章`}</h2>
            </div>
            <div className="chapter-editor__meta">
              {session.negative_count + session.reference_sample_count > 0 && (
                <button
                  type="button"
                  className="text-link chapter-editor__guidance"
                  onClick={openGuidance}
                  title="本章会带上这些负向词条与场景参考样本"
                >
                  约束 {session.negative_count + session.reference_sample_count}
                </button>
              )}
              <span className={cx("word-meter", Boolean(target) && words > target * 1.25 && "is-over")}>
                {formatNumber(words)}
                <em>/ {target ? formatNumber(target) : "—"} 字</em>
              </span>
              {dirty && <span className="dirty-mark">未保存</span>}
              <Button
                size="sm"
                variant="ghost"
                disabled={!dirty || approved || Boolean(activeJob)}
                loading={busy}
                icon={<span className="brush-mark">存</span>}
                onClick={() => void save()}
              >
                保存
              </Button>
            </div>
          </div>

          {plan && (
            <details className="chapter-plan">
              <summary>本章计划</summary>
              <p className="chapter-plan__summary">{plan.summary}</p>
              <div className="chapter-plan__grid">
                <span>
                  <em>功能</em>
                  {plan.purpose}
                </span>
                <span>
                  <em>冲突</em>
                  {plan.conflict}
                </span>
                <span>
                  <em>转折</em>
                  {plan.turn}
                </span>
                <span>
                  <em>视角</em>
                  {plan.pov} · {plan.setting}
                </span>
              </div>
              <ol className="beat-list">
                {plan.beats.map((beat, index) => (
                  <li key={index}>{beat}</li>
                ))}
              </ol>
            </details>
          )}

          {chapter && chapter.warnings.length > 0 && (
            <div className="chapter-warnings" role="status">
              <strong>写作提示</strong>
              <ul>
                {chapter.warnings.map((warning, index) => (
                  <li key={index}>{warning}</li>
                ))}
              </ul>
            </div>
          )}

          {chapter ? (
            <textarea
              className="manuscript-editor"
              value={text}
              onChange={(event) => {
                setText(event.target.value);
                setDirty(true);
              }}
              disabled={approved}
              spellCheck={false}
              placeholder="从这里开始写这一章……"
            />
          ) : (
            <div className="chapter-empty">
              <div className="chapter-empty__rule" />
              <h3>{plan?.title || "这一章还没开始"}</h3>
              <p>
                {plan?.summary || "章纲里还没有这一章的计划。"}
              </p>
              {!approved && (
                <div className="chapter-empty__actions">
                  <Button
                    variant="seal"
                    loading={busy}
                    disabled={Boolean(activeJob)}
                    icon={<span className="brush-mark">写</span>}
                    onClick={() => void generate(selected || 1)}
                  >
                    写第 {selected} 章
                  </Button>
                  <TextInput
                    value={feedback}
                    onChange={(event) => setFeedback(event.target.value)}
                    placeholder="给这一章一个额外要求（可选）"
                  />
                </div>
              )}
            </div>
          )}

          {chapter && (
            <div className="chapter-editor__foot">
              <div className="chapter-memory">
                <details>
                  <summary>本章记忆与连续性</summary>
                  <p>{chapter.summary}</p>
                  {chapter.continuity_facts.length > 0 && (
                    <ul>
                      {chapter.continuity_facts.map((fact, index) => (
                        <li key={index}>{fact}</li>
                      ))}
                    </ul>
                  )}
                </details>
              </div>
              {!approved && (
                <div className="chapter-regen">
                  <TextInput
                    value={feedback}
                    onChange={(event) => setFeedback(event.target.value)}
                    placeholder="重写这一章的要求（可选）"
                  />
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={Boolean(activeJob)}
                    onClick={() => void generate(selected || 1)}
                  >
                    重写本章
                  </Button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      <div className="stage-footer">
        <div className="stage-footer__note">
          {approved
            ? "正文已确认。若要改稿，先重新打开正文阶段。"
            : allWritten
              ? "全部章节已有初稿。确认后进入全书校对。"
              : `还有 ${Math.max(0, session.planned_chapters - session.written_chapters)} 章未写。`}
        </div>
        <div className="stage-footer__actions">
          {approved ? (
            <Button variant="secondary" onClick={() => void actions.reopen("chapters")}>
              重新打开正文
            </Button>
          ) : (
            <>
              <Button
                variant="ghost"
                disabled={!nextPlanned || Boolean(activeJob)}
                onClick={() => nextPlanned && void generate(nextPlanned.number)}
              >
                写下一章
              </Button>
              <Button
                variant="seal"
                icon={<span className="brush-mark">定</span>}
                loading={busy}
                disabled={!allWritten || Boolean(activeJob)}
                onClick={() => void actions.approve("chapters")}
              >
                确认正文并校对
              </Button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
